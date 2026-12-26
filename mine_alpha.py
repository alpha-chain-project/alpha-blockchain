#!/usr/bin/env python3
"""mine_alpha — solo miner for Alpha mainnet.

The node builds the block template. This miner grinds the nonce on the
CPU processes you ask for, and on the GPU when OpenCL hashing matches
the node's proof-of-work. A found nonce is submitted back to the node,
which checks it before the block is accepted.

Usage:
    python alphad.py --chain main --datadir ./data-mainnet
    python mine_alpha.py --threads 8 --address alpha1...
"""
import argparse
import base64
import json
import multiprocessing as mp
import os
import sys
import time
import urllib.error
import urllib.request

from alpha.block import pow_digest


CPU_NONCE_LIMIT = 0x80000000
GPU_NONCE_START = 0x80000000
GPU_BATCH = 262144
WORK_REFRESH_SECS = 20


def detect_cores():
    try:
        cores = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cores = os.cpu_count() or 1
    return max(1, cores)


def friendly_error(e, host, port):
    if isinstance(e, urllib.error.URLError):
        r = getattr(e, "reason", e)
        if isinstance(r, ConnectionRefusedError) or "refused" in str(r):
            return (f"cannot reach node at {host}:{port} — is alphad "
                    f"running?")
        if "timed out" in str(r).lower():
            return "node took too long to answer"
        return f"network error: {r}"
    return str(e)


def rpc_call(host, port, method, params, cookie, timeout=30):
    req = urllib.request.Request(
        f"http://{host}:{port}",
        data=json.dumps({"jsonrpc": "2.0", "id": 1,
                         "method": method, "params": params}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(
                     cookie.encode()).decode()})
    r = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r["result"]


def node_behind(host, port, cookie):
    """True when the node is still connecting, or a peer is ahead.

    A missing handshake used to look like a caught-up node, so the miner
    started on a stale tip while the node was still joining the network.
    """
    try:
        height = int(rpc_call(host, port, "getblockcount", [], cookie))
        peers = rpc_call(host, port, "getpeerinfo", [], cookie)
    except Exception:
        return True, 0, 0
    handshaken = [p for p in (peers or []) if p.get("handshake")]
    if not handshaken:
        return True, height, height
    best = height
    for p in handshaken:
        best = max(best, int(p.get("startingheight") or 0))
    return best > height + 6, height, best


def node_reachable(host, port, cookie):
    try:
        rpc_call(host, port, "getblockcount", [], cookie, timeout=8)
        return True
    except Exception:
        return False


def cpu_worker(tid, nthreads, header, target_arr, version_v, generation,
               lock, hashes, found_q, stop):
    """One process, one core. Counts every hash it actually performs."""
    local_gen = -1
    nonce = tid
    buf = bytearray(80)
    tb = b"\xff" * 32
    version = 1
    local = 0
    # Event.is_set() takes a process-wide lock. Checking it on every hash
    # made eight workers slower than one. Check it once per batch.
    while True:
        if stop.is_set():
            break
        gen = generation.value
        if gen != local_gen:
            with lock:
                buf[:76] = bytes(header)
                tb = bytes(target_arr)
                version = int(version_v.value)
                local_gen = int(generation.value)
            nonce = tid
            if local_gen <= 0:
                time.sleep(0.05)
                continue
        if local_gen <= 0:
            time.sleep(0.05)
            continue
        for _ in range(8192):
            if nonce >= CPU_NONCE_LIMIT:
                nonce = tid
            buf[76] = nonce & 0xFF
            buf[77] = (nonce >> 8) & 0xFF
            buf[78] = (nonce >> 16) & 0xFF
            buf[79] = (nonce >> 24) & 0xFF
            digest = pow_digest(bytes(buf), version)
            local += 1
            if digest[::-1] <= tb:
                found_q.put((local_gen, nonce, "cpu"))
                nonce = (nonce + nthreads) & 0xFFFFFFFF
                break
            nonce += nthreads
        if local:
            with hashes.get_lock():
                hashes.value += local
            local = 0
    if local:
        with hashes.get_lock():
            hashes.value += local


def write_status(datadir, payload):
    try:
        path = os.path.join(datadir, "miner-status.json")
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(payload, f)
        os.replace(tmp, path)
    except OSError:
        pass


def publish_work(work, header, target_arr, version_v, generation, lock):
    prefix = bytes.fromhex(work["data"])
    if len(prefix) != 76:
        raise RuntimeError("node returned a header that is not 76 bytes")
    target = int(work["target"], 16)
    with lock:
        header[:] = prefix
        target_arr[:] = target.to_bytes(32, "big")
        version_v.value = int(work["version"])
        generation.value += 1
        return int(generation.value)


def verify_nonce(prefix, nonce, version, target):
    hdr = prefix + (nonce & 0xFFFFFFFF).to_bytes(4, "little")
    digest = pow_digest(hdr, version)
    return int.from_bytes(digest, "little") <= target, digest


def main():
    mp.freeze_support()
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpchost", default="127.0.0.1")
    ap.add_argument("--rpcport", type=int, default=8332)
    ap.add_argument("--datadir", default="./data-mainnet")
    ap.add_argument("--address", default=None,
                    help="payout address (default: node wallet)")
    ap.add_argument("--threads", type=int, default=0,
                    help="CPU processes. 0 = every logical processor")
    ap.add_argument("--no-gpu", action="store_true",
                    help="mine on CPU only")
    ap.add_argument("--maxtries", type=int, default=5_000_000,
                    help="kept so older launch commands still start")
    ap.add_argument("--timeout", type=int, default=1800,
                    help="kept so older launch commands still start")
    ap.add_argument("--blocks", type=int, default=0,
                    help="stop after N accepted blocks (0 = forever)")
    a = ap.parse_args()

    cores = detect_cores()
    if a.threads <= 0:
        a.threads = cores
    a.threads = max(1, a.threads)

    cookie = None
    addr = a.address
    print("waiting for the local node — if the node or internet drops, "
          "the miner keeps retrying and continues when it is back")
    while True:
        try:
            with open(os.path.join(a.datadir, ".cookie")) as f:
                cookie = f.read().strip()
            rpc_call(a.rpchost, a.rpcport, "getblockcount", [], cookie,
                     timeout=10)
            if not addr:
                addr = rpc_call(a.rpchost, a.rpcport, "getnewaddress",
                                [], cookie, timeout=60)
            break
        except Exception as e:
            print(f"node not ready ({friendly_error(e, a.rpchost, a.rpcport)}) "
                  f"— retrying", flush=True)
            time.sleep(5)

    gpu = None
    gpu_name = None
    if not a.no_gpu:
        from alpha.opencl_pow import try_open_gpu
        gpu, gpu_err = try_open_gpu()
        if gpu is not None:
            gpu_name = gpu.name
            print(f"GPU: {gpu_name} ({gpu.compute_units} compute unit(s)) "
                  f"— OpenCL hash matches the node")
        else:
            print(f"GPU: not used ({gpu_err})")
    else:
        print("GPU: disabled by --no-gpu")

    print(f"Alpha miner | CPU processes {a.threads} on {cores} logical "
          f"processor(s) | paying {addr}")
    print(f"node {a.rpchost}:{a.rpcport} | hashrate is counted from hashes "
          f"actually performed | Ctrl+C to stop")

    header = mp.Array("B", 76, lock=False)
    target_arr = mp.Array("B", 32, lock=False)
    version_v = mp.Value("I", 0)
    generation = mp.Value("I", 0)
    hashes = mp.Value("Q", 0)
    lock = mp.Lock()
    found_q = mp.Queue()
    stop = mp.Event()
    workers = [
        mp.Process(target=cpu_worker,
                   args=(i, a.threads, header, target_arr, version_v,
                         generation, lock, hashes, found_q, stop),
                   daemon=True)
        for i in range(a.threads)
    ]
    for p in workers:
        p.start()

    blocks = 0
    gpu_hashes = 0
    work = None
    work_gen = 0
    gpu_nonce = GPU_NONCE_START
    last_refresh = 0.0
    last_report = time.time()
    last_cpu = 0
    last_gpu = 0
    last_node_check = 0.0
    behind, height, best = False, 0, 0

    try:
        while not stop.is_set():
            now = time.time()
            if now - last_node_check >= 2:
                if not node_reachable(a.rpchost, a.rpcport, cookie):
                    print(f"[{time.strftime('%H:%M:%S')}] node offline — "
                          f"waiting to reconnect", flush=True)
                    last_node_check = now
                    time.sleep(3)
                    continue
                behind, height, best = node_behind(
                    a.rpchost, a.rpcport, cookie)
                last_node_check = now
            if behind:
                if best <= height:
                    print(f"[{time.strftime('%H:%M:%S')}] node is connecting "
                          f"to the network at height {height} — mining paused",
                          flush=True)
                else:
                    print(f"[{time.strftime('%H:%M:%S')}] node is syncing "
                          f"({height} < peer {best}) — mining paused",
                          flush=True)
                time.sleep(5)
                continue

            now = time.time()
            need_work = (
                work is None
                or now - last_refresh >= WORK_REFRESH_SECS
                or (work is not None and height >= int(work.get("height") or 0))
            )
            if need_work:
                try:
                    fresh = rpc_call(a.rpchost, a.rpcport, "getwork",
                                     [addr], cookie, timeout=30)
                    work = fresh
                    work_gen = publish_work(
                        work, header, target_arr, version_v, generation, lock)
                    gpu_nonce = GPU_NONCE_START
                    last_refresh = time.time()
                except Exception as e:
                    msg = friendly_error(e, a.rpchost, a.rpcport)
                    if "rate limited" in msg:
                        last_refresh = time.time()
                    elif work is None or "rate limited" not in msg:
                        print(f"[{time.strftime('%H:%M:%S')}] getwork: {msg}",
                              flush=True)
                    if work is None:
                        time.sleep(2)
                        continue

            # GPU batch on the upper half of the nonce space
            if gpu is not None and work is not None:
                prefix = bytes.fromhex(work["data"])
                target = int(work["target"], 16)
                version = int(work["version"])
                if gpu_nonce < GPU_NONCE_START or gpu_nonce >= 0xFFFFFFFF - GPU_BATCH:
                    gpu_nonce = GPU_NONCE_START
                try:
                    done, found = gpu.mine_batch(
                        prefix, gpu_nonce, GPU_BATCH, target, version)
                    gpu_hashes += done
                    gpu_nonce = (gpu_nonce + GPU_BATCH) & 0xFFFFFFFF
                    if found is not None:
                        found_q.put((work_gen, found, "gpu"))
                except Exception as e:
                    print(f"[{time.strftime('%H:%M:%S')}] GPU stopped: {e}",
                          flush=True)
                    try:
                        gpu.close()
                    except Exception:
                        pass
                    gpu = None

            # accept a nonce only after the CPU digest meets the target
            while True:
                try:
                    gen, nonce, source = found_q.get_nowait()
                except Exception:
                    break
                if work is None or gen != work_gen:
                    continue
                prefix = bytes.fromhex(work["data"])
                version = int(work["version"])
                target = int(work["target"], 16)
                ok, _digest = verify_nonce(prefix, nonce, version, target)
                if not ok:
                    print(f"[{time.strftime('%H:%M:%S')}] rejected {source} "
                          f"nonce {nonce}: digest does not meet target",
                          flush=True)
                    continue
                try:
                    res = rpc_call(a.rpchost, a.rpcport, "submitwork",
                                   [work["workid"], int(nonce)], cookie,
                                   timeout=60)
                except Exception as e:
                    print(f"[{time.strftime('%H:%M:%S')}] submitwork: "
                          f"{friendly_error(e, a.rpchost, a.rpcport)}",
                          flush=True)
                    continue
                if res.get("accepted"):
                    blocks += 1
                    print(f"[{time.strftime('%H:%M:%S')}] block accepted "
                          f"#{blocks} height {res.get('height')} "
                          f"hash {res.get('hash')} via {source}",
                          flush=True)
                    work = None
                    if a.blocks and blocks >= a.blocks:
                        stop.set()
                else:
                    print(f"[{time.strftime('%H:%M:%S')}] submitwork: {res}",
                          flush=True)
                    work = None

            now = time.time()
            if now - last_report >= 5:
                cpu_now = hashes.value
                gpu_now = gpu_hashes
                dt = max(0.001, now - last_report)
                cpu_rate = (cpu_now - last_cpu) / dt
                gpu_rate = (gpu_now - last_gpu) / dt
                total = cpu_rate + gpu_rate
                alive = sum(1 for p in workers if p.is_alive())
                height_s = work.get("height") if work else height
                print(f"[{time.strftime('%H:%M:%S')}] {total/1e6:.3f} MH/s  "
                      f"CPU {cpu_rate/1e6:.3f}  GPU {gpu_rate/1e6:.3f}  "
                      f"workers {alive}/{a.threads}  height {height_s}  "
                      f"blocks {blocks}",
                      flush=True)
                write_status(a.datadir, {
                    "hashrate": total,
                    "cpu_hashrate": cpu_rate,
                    "gpu_hashrate": gpu_rate,
                    "threads": a.threads,
                    "workers_alive": alive,
                    "gpu": gpu_name,
                    "blocks": blocks,
                    "updated": now,
                })
                last_report = now
                last_cpu = cpu_now
                last_gpu = gpu_now
                window_cpu = cpu_rate
                window_gpu = gpu_rate

            if gpu is None:
                time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for p in workers:
            p.join(timeout=2)
            if p.is_alive():
                p.terminate()
        if gpu is not None:
            try:
                gpu.close()
            except Exception:
                pass
        print("\nstopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
