#!/usr/bin/env python3
"""stratum_miner — reference stratum mining client for Alpha.

Connects to an alphad stratum server (:8335), authorizes with your ALPHA
payout address, grinds nonces on all CPU threads and submits shares —
the same protocol real mining software uses.

Usage:
    python stratum_miner.py --host 68.178.163.58 --port 8335 \
        --address alpha1q... --threads 8
"""
import argparse
import json
import os
import socket
import struct
import sys
import threading
import time
from hashlib import sha256

from alpha.block import pow_digest
from alpha.transaction import Transaction
from alpha.utils import compact_to_target


def dsha(b: bytes) -> bytes:
    return sha256(sha256(b).digest()).digest()


class StratumMiner:
    def __init__(self, host, port, address, threads, password="",
                 pool=False, eno2_bias=0, use_gpu=False):
        self.host, self.port, self.address = host, port, address
        self.password = password
        self.pool = pool
        self.nthreads = threads
        self.eno2_bias = eno2_bias      # per-process extranonce2 offset
        self.use_gpu = use_gpu
        self.gpu = None
        self.gpu_hashes = 0
        self.sock = None
        self.link_up = False
        self.job = None              # latest notify
        self.eno2 = 0
        self.submitted = set()       # (jobid, nonce) already tried
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.blocks_found = 0
        self.shares_found = 0
        self.share_diff = 0.0        # from mining.set_difficulty
        self.hash_count = 0          # total hashes tried (all workers)
        self._hash_lock = threading.Lock()
        self.worker_errors = []      # recent worker exceptions

    # -- wire ------------------------------------------------------------
    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), 10)
        self.sock.settimeout(None)
        self._send({"id": 1, "method": "mining.subscribe",
                    "params": ["stratum_miner/1.0"]})
        self._send({"id": 2, "method": "mining.extranonce.subscribe",
                    "params": []})
        self._send({"id": 3, "method": "mining.authorize",
                    "params": [self.address + ("@pool" if self.pool else ""),
                               self.password]})
        threading.Thread(target=self._reader, daemon=True).start()

    def _send(self, obj):
        sock = self.sock
        if sock is None:
            self.link_up = False
            return
        try:
            sock.sendall((json.dumps(obj) + "\n").encode())
        except OSError:
            self.link_up = False

    def _reader(self):
        buf = b""
        while not self.stop.is_set():
            try:
                data = self.sock.recv(65536)
            except OSError:
                break
            if not data:
                break
            self.link_up = True
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    self._dispatch(json.loads(line))
                except Exception as e:
                    print("dispatch error:", e)
        self.link_up = False         # run() reconnects when the link returns

    def _dispatch(self, msg):
        # notify: [null, jobid, prevhash, coinb1, coinb2, branch[], ver, bits, ntime, clean]
        if isinstance(msg, list) and len(msg) > 8 and msg[0] is None \
                and isinstance(msg[1], str):
            with self.lock:
                self.eno2 = (self.eno2 + 1) & 0xFFFFFFFF
                self.job = {
                    "id": msg[1], "prev": msg[2], "coinb1": msg[3],
                    "coinb2": msg[4], "branch": msg[5], "eno2": self.eno2,
                    "version": int(msg[6], 16), "bits": int(msg[7], 16),
                    "ntime": int(msg[8], 16),
                }
            return
        # replies: dicts
        if isinstance(msg, dict):
            # vardiff push: mining.set_difficulty
            if msg.get("method") == "mining.set_difficulty":
                try:
                    self.share_diff = float(msg["params"][0])
                except Exception:
                    pass
                return
            res = msg.get("result")
            if msg.get("id") == 3:
                print("authorize:", "OK" if res else "FAILED")
                if not res:
                    self.stop.set()
            elif msg.get("id") is None and res is True:
                self.blocks_found += 1
                print(f"*** BLOCK FOUND #{self.blocks_found} ***")
            elif msg.get("id") is None and res is False:
                print("share rejected:", msg.get("error"))

    # -- mining -----------------------------------------------------------
    def _header_prefix(self, job, eno2=None):
        """First 76 bytes of the block header for this job."""
        if eno2 is None:
            eno2 = job["eno2"]
        cb = Transaction.deserialize(
            bytes.fromhex(job["coinb1"]) +
            eno2.to_bytes(4, "big") +
            bytes.fromhex(job["coinb2"]))
        # merkle root: coinbase txid + branch (coinbase is always leftmost)
        root = cb.txid()
        for h in job["branch"]:
            sib = bytes.fromhex(h)[::-1]
            root = dsha(root + sib)
        prev = bytes.fromhex(job["prev"])[::-1]
        # 76-byte prefix: version+prevhash+merkle+time+bits (nonce patched later)
        return (struct.pack("<i", job["version"]) + prev + root
                + struct.pack("<II", job["ntime"], job["bits"]))

    # DIFF1_TARGET must match alpha/stratum.py — used to convert the
    # server's mining.set_difficulty float back into a share target int
    DIFF1 = 1 << 224

    def _share_target(self):
        """Current pool share target as int, or None in solo mode."""
        if not self.pool:
            return None
        with self.lock:
            d = self.share_diff
        if d <= 0:
            return None
        return int(self.DIFF1 / d)

    def _worker(self, tid):
        target = None
        share_target = None
        prefix = None
        jid = None
        eno2 = 0
        n = tid
        local_hashes = 0
        try:
            self._worker_loop(tid, target, share_target, prefix, jid,
                              eno2, n, local_hashes)
        except Exception as e:
            # a dead worker must never be silent — log it and let the
            # supervisor see the process is no longer mining
            msg = f"worker-{tid} died: {e!r}"
            print(msg, flush=True)
            with self._hash_lock:
                self.worker_errors.append(msg)
                del self.worker_errors[:-10]
            self.stop.set()

    def _worker_loop(self, tid, target, share_target, prefix, jid,
                     eno2, n, local_hashes):
        while not self.stop.is_set():
            with self.lock:
                job = self.job
            if job is None:
                time.sleep(0.2)
                continue
            if job["id"] != jid:
                jid = job["id"]
                eno2 = (job["eno2"] + self.eno2_bias) & 0xFFFFFFFF
                prefix = self._header_prefix(job, eno2)
                target = compact_to_target(job["bits"])
                n = tid
            share_target = self._share_target()
            buf = bytearray(prefix + b"\x00\x00\x00\x00")  # 80 bytes total
            nonce_limit = 0x80000000 if self.use_gpu else 0x100000000
            since_check = 0
            while n < nonce_limit and not self.stop.is_set():
                # A new block or mempool job must interrupt this nonce
                # range. Otherwise a solution is found on a dead job and
                # dropped, and the payout transactions sit in the mempool.
                if since_check >= 4096:
                    since_check = 0
                    with self.lock:
                        current = self.job["id"] if self.job else None
                    if current != jid:
                        break
                buf[76] = n & 0xFF
                buf[77] = (n >> 8) & 0xFF
                buf[78] = (n >> 16) & 0xFF
                buf[79] = (n >> 24) & 0xFF
                dv = int.from_bytes(
                    pow_digest(bytes(buf), job["version"]), "little")
                if dv <= target:
                    self._submit(jid, eno2, n)
                    n += self.nthreads   # skip past the found nonce
                    break
                if share_target is not None and dv <= share_target:
                    self._submit(jid, eno2, n)
                    self.shares_found += 1
                    if self.shares_found % 50 == 0:
                        print(f"shares: {self.shares_found}")
                n += self.nthreads
                local_hashes += 1
                since_check += 1
                if local_hashes >= 65536:
                    with self._hash_lock:
                        self.hash_count += local_hashes
                    local_hashes = 0
            nonce_limit = 0x80000000 if self.use_gpu else 0x100000000
            if n >= nonce_limit:
                # nonce space exhausted — bump extranonce2 for fresh work
                # instead of re-grinding identical hashes forever
                with self.lock:
                    job = self.job
                if job is not None and job["id"] == jid:
                    eno2 = (eno2 + 1) & 0xFFFFFFFF
                    prefix = self._header_prefix(job, eno2)
                else:
                    jid = None
                n = tid
            # nonce space done for this job — wait for next notify
            time.sleep(0.05)

    def _submit(self, jid, eno2, nonce):
        with self.lock:
            job = self.job
            if job is None or job["id"] != jid:
                return
            ntime = "%08x" % job["ntime"]
        self._send({"id": None, "method": "mining.submit",
                    "params": ["w0", jid,
                               eno2.to_bytes(4, "big").hex(),
                               ntime, "%08x" % nonce]})

    def _gpu_loop(self):
        from alpha.opencl_pow import try_open_gpu
        gpu, err = try_open_gpu()
        if gpu is None:
            print(f"GPU: not used ({err})", flush=True)
            self.use_gpu = False
            return
        self.gpu = gpu
        print(f"GPU: {gpu.name} — OpenCL hash matches the node", flush=True)
        nonce = 0x80000000
        batch = 131072
        job_id = None
        prefix = None
        version = 1
        target = 0
        eno2 = 0
        try:
            while not self.stop.is_set():
                with self.lock:
                    job = self.job
                if job is None:
                    time.sleep(0.2)
                    continue
                if job["id"] != job_id:
                    job_id = job["id"]
                    eno2 = (job["eno2"] + self.eno2_bias) & 0xFFFFFFFF
                    prefix = self._header_prefix(job, eno2)
                    version = job["version"]
                    target = compact_to_target(job["bits"])
                    nonce = 0x80000000
                share_target = self._share_target() or target
                if nonce < 0x80000000 or nonce > 0xFFFFFFFF - batch:
                    nonce = 0x80000000
                done, found = gpu.mine_batch(
                    prefix, nonce, batch, share_target, version)
                self.gpu_hashes += done
                nonce = (nonce + batch) & 0xFFFFFFFF
                if found is None:
                    continue
                hdr = prefix + (found & 0xFFFFFFFF).to_bytes(4, "little")
                digest = int.from_bytes(pow_digest(hdr, version), "little")
                if digest <= share_target:
                    self._submit(job_id, eno2, found)
                    if digest <= target:
                        pass
                    else:
                        self.shares_found += 1
        except Exception as e:
            print(f"GPU stopped: {e}", flush=True)
            self.use_gpu = False
        finally:
            try:
                gpu.close()
            except Exception:
                pass

    def run(self):
        if self.use_gpu:
            threading.Thread(target=self._gpu_loop, daemon=True).start()
        threads = [threading.Thread(target=self._worker, args=(i,),
                                    daemon=True)
                   for i in range(self.nthreads)]
        for t in threads:
            t.start()
        last = time.time()
        last_hashes = 0
        try:
            while not self.stop.is_set():
                try:
                    self.connect()
                    self.link_up = True
                    print(f"connected to {self.host}:{self.port}", flush=True)
                except Exception as e:
                    print(f"node offline ({e}) — reconnecting", flush=True)
                    self.link_up = False
                    time.sleep(3)
                    continue
                while self.link_up and not self.stop.is_set():
                    time.sleep(1)
                    now = time.time()
                    if now - last < 30:
                        continue
                    with self._hash_lock:
                        hc = self.hash_count + self.gpu_hashes
                        errs = self.worker_errors[-1:] if self.worker_errors else []
                    rate = (hc - last_hashes) / (now - last)
                    alive = sum(1 for t in threads if t.is_alive())
                    print(f"[miner] {rate/1e6:.2f} MH/s | workers {alive}/{len(threads)}"
                          f" | blocks {self.blocks_found} | shares {self.shares_found}"
                          + (f" | last error: {errs[0]}" if errs else ""),
                          flush=True)
                    last, last_hashes = now, hc
                    if self.job is not None and alive == 0:
                        print("[miner] all workers dead — exiting", flush=True)
                        self.stop.set()
                        break
                if self.stop.is_set():
                    break
                print("connection lost — waiting to reconnect", flush=True)
                with self.lock:
                    self.job = None
                try:
                    if self.sock:
                        self.sock.close()
                except Exception:
                    pass
                self.sock = None
                time.sleep(3)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop.set()
            try:
                if self.sock:
                    self.sock.close()
            except Exception:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8335)
    ap.add_argument("--address", required=True)
    ap.add_argument("--password", default=os.environ.get(
        "ALPHA_STRATUM_PASSWORD", ""),
        help="stratum secret (or set ALPHA_STRATUM_PASSWORD)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--pool", action="store_true",
                    help="pool mode: shares earn pro-rata block rewards "
                         "(username sent as <address>@pool)")
    a = ap.parse_args()
    if not a.password:
        print("warning: no stratum password — server may reject authorize")
    if a.threads > 1:
        # threads share the GIL — CPU-bound grinding needs one process
        # per core. Each child runs its own stratum session + worker.
        import multiprocessing as mp
        # each child gets a distinct extranonce2 bias so workers never
        # grind identical (coinbase, nonce) pairs
        step = 0x100000000 // a.threads
        configs = [(a.host, a.port, a.address, a.password, a.pool,
                    i * step, i == 0) for i in range(a.threads)]
        procs = [mp.Process(target=_miner_process, args=cfg, daemon=True)
                 for cfg in configs]
        for p in procs:
            p.start()
        try:
            while True:
                dead = [i for i, p in enumerate(procs) if not p.is_alive()]
                if not dead:
                    time.sleep(2)
                    continue
                for i in dead:
                    print(f"[miner] worker process {i} exited — restarting",
                          flush=True)
                    procs[i] = mp.Process(target=_miner_process,
                                          args=configs[i], daemon=True)
                    procs[i].start()
                time.sleep(2)
        except KeyboardInterrupt:
            pass
        for p in procs:
            p.terminate()
    else:
        StratumMiner(a.host, a.port, a.address, 1, a.password,
                     pool=a.pool, use_gpu=True).run()


def _miner_process(host, port, address, password, pool, bias=0, use_gpu=False):
    StratumMiner(host, port, address, 1, password, pool=pool,
                 eno2_bias=bias, use_gpu=use_gpu).run()


if __name__ == "__main__":
    main()
