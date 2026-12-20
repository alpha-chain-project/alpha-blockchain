"""Detect a node/miner that is already running, and pair nearby agents.

The agent must attach to processes it did not start. Closing the agent
must leave those processes alone. Pairing never puts the API token on
the LAN beacon — the token is released only after the mining PC allows
the request, or after the operator types the on-screen pairing code.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import time
import urllib.request
from pathlib import Path

BEACON_PORT = 18787
BEACON_MAGIC = "ALPHAAGENT1"
CODE_TTL_SEC = 600
PAIR_WAIT_SEC = 60

NODE_MARKERS = ("alphad.py", "alphad.exe", "alphad")
MINER_MARKERS = ("mine_alpha.py", "mine_alpha.exe", "mine_alpha",
                 "stratum_miner.py", "stratum_miner.exe", "stratum_miner",
                 "pool_miner.py", "pool_miner.exe", "pool_miner")
WEB_MARKERS = ("alphaweb.py", "alphaweb.exe", "alphaweb")


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def _cmdline(proc):
    try:
        parts = proc.cmdline() or []
    except Exception:
        parts = []
    return " ".join(parts).lower(), parts


def _arg_after(parts, flag):
    low = [p.lower() for p in parts]
    if flag in low:
        i = low.index(flag)
        if i + 1 < len(parts):
            return parts[i + 1]
    prefix = flag + "="
    for p in parts:
        if p.lower().startswith(prefix):
            return p.split("=", 1)[1]
    return None


def _read_cookie(datadir):
    if not datadir:
        return None
    path = Path(datadir) / ".cookie"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _cookie_dirs(node=None):
    """Places a running node may keep data-mainnet/.cookie."""
    node = node or {}
    dirs = []
    for raw in (node.get("datadir"), node.get("cwd"), node.get("exe_dir")):
        if raw:
            dirs.append(Path(raw))
            dirs.append(Path(raw) / "data-mainnet")
    dirs.extend([
        Path.cwd() / "data-mainnet",
        Path(__file__).resolve().parent / "data-mainnet",
        Path(__file__).resolve().parent.parent / "data-mainnet",
    ])
    if getattr(__import__("sys"), "frozen", False):
        exe_dir = Path(__import__("sys").executable).resolve().parent
        dirs.append(exe_dir / "data-mainnet")
        dirs.append(exe_dir.parent / "data-mainnet")
    seen = set()
    out = []
    for d in dirs:
        key = str(d).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def _cookie_from_process(pid):
    if not pid:
        return None, None
    try:
        import psutil
        proc = psutil.Process(int(pid))
        for opened in proc.open_files():
            path = Path(opened.path)
            if path.name == ".cookie" and path.exists():
                cookie = path.read_text(encoding="utf-8").strip()
                if cookie:
                    return cookie, str(path.parent)
    except Exception:
        return None, None
    return None, None


def ensure_node_rpc(node):
    """Fill cookie, datadir and rpcport until local RPC answers."""
    node = dict(node or {})
    rpcport = int(node.get("rpcport") or 8332)
    node["rpcport"] = rpcport
    cookie = node.get("cookie")
    if cookie and _rpc(rpcport, cookie, "getblockchaininfo"):
        return node
    opened, datadir = _cookie_from_process(node.get("pid"))
    if opened and _rpc(rpcport, opened, "getblockchaininfo"):
        node["cookie"] = opened
        node["datadir"] = datadir
        return node
    for folder in _cookie_dirs(node):
        cookie = _read_cookie(folder)
        if cookie and _rpc(rpcport, cookie, "getblockchaininfo"):
            node["cookie"] = cookie
            node["datadir"] = str(folder)
            return node
    return node


def _exe_dir(proc):
    try:
        return str(Path(proc.exe()).resolve().parent)
    except Exception:
        return ""


def _resolve_datadir(parts, cwd, exe_dir, kind):
    datadir = _arg_after(parts, "--datadir")
    folder = "data-validator" if kind == "validator" else "data-mainnet"
    candidates = []
    if datadir:
        raw = Path(datadir)
        if raw.is_absolute():
            candidates.append(raw)
        else:
            if cwd:
                candidates.append(Path(cwd) / raw)
            if exe_dir:
                candidates.append(Path(exe_dir) / raw)
    for base in (cwd, exe_dir):
        if base:
            candidates.append(Path(base) / folder)
    seen = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if (cand / ".cookie").exists() or cand.exists():
            return str(cand)
    return str(candidates[0]) if candidates else None


def _rpc(rpcport, cookie, method, params=None, timeout=4):
    if not cookie:
        return None
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                       "params": params or []}).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{int(rpcport)}/",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Basic " + __import__("base64").b64encode(
                cookie.encode()).decode(),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode("utf-8"))
        if out.get("error"):
            return None
        return out.get("result")
    except Exception:
        return None


def _port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.3):
            return True
    except OSError:
        return False


def _classify(name, cmd):
    blob = f"{name} {cmd}".lower()
    if any(m in blob for m in WEB_MARKERS):
        return "web"
    if any(m in blob for m in MINER_MARKERS):
        return "miner"
    if any(m in blob for m in NODE_MARKERS) or name.lower() in ("alphad.exe", "alphad"):
        if "--rpcport 8342" in blob or "--rpcport=8342" in blob or "data-validator" in blob:
            return "validator"
        return "node"
    return None


def detect_local_runtime():
    """Return currently running local Alpha modules and node RPC details."""
    found = {"node": None, "miner": None, "validator": None, "web": None}
    try:
        import psutil
    except ImportError:
        psutil = None

    if psutil:
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = proc.info.get("name") or ""
                cmd, parts = _cmdline(proc)
                kind = _classify(name, cmd)
                if not kind or found[kind]:
                    continue
                cwd = ""
                try:
                    cwd = proc.cwd()
                except Exception:
                    cwd = ""
                exe_dir = _exe_dir(proc)
                item = {
                    "pid": proc.pid,
                    "name": name,
                    "cmdline": parts,
                    "cwd": cwd or exe_dir,
                    "exe_dir": exe_dir,
                    "attached": True,
                }
                if kind in ("node", "validator"):
                    datadir = _resolve_datadir(parts, cwd, exe_dir, kind)
                    rpcport = _arg_after(parts, "--rpcport")
                    if not rpcport:
                        rpcport = 8342 if kind == "validator" else 8332
                    item["datadir"] = datadir
                    item["rpcport"] = int(rpcport)
                    item["cookie"] = _read_cookie(datadir)
                    item = ensure_node_rpc(item)
                if kind == "miner":
                    item["threads"] = _arg_after(parts, "--threads")
                    item["address"] = _arg_after(parts, "--address")
                    item["rpcport"] = _arg_after(parts, "--rpcport") or 8332
                found[kind] = item
            except Exception:
                continue

    if not found["node"] and _port_open(8332):
        cookie = None
        datadir = None
        for cand in (Path.cwd() / "data-mainnet",
                     Path(__file__).resolve().parent.parent / "data-mainnet",
                     Path(__file__).resolve().parent / "data-mainnet"):
            cookie = _read_cookie(cand)
            if cookie:
                datadir = str(cand)
                break
        found["node"] = ensure_node_rpc({
            "pid": 0, "name": "alphad", "cmdline": [], "cwd": "",
            "attached": True, "datadir": datadir, "rpcport": 8332,
            "cookie": cookie,
        })
    if not found["miner"] and found["node"]:
        # A local node can be hashing even when the miner window title is gone.
        pass
    return found


def local_miner_stats(runtime=None):
    """Live state of the miner process on this PC."""
    runtime = runtime or detect_local_runtime()
    miner = runtime.get("miner") or {}
    if not miner:
        return {"running": False, "cpu": None, "threads": None,
                "address": None, "pid": 0}
    pid = int(miner.get("pid") or 0)
    cpu = None
    if pid:
        try:
            import psutil
            proc = psutil.Process(pid)
            cpu = proc.cpu_percent(interval=None)
        except Exception:
            cpu = None
    threads = miner.get("threads")
    try:
        threads = int(threads) if threads not in (None, "") else None
    except (TypeError, ValueError):
        threads = None
    hashrate = None
    for cand in (
        Path.cwd() / "data-mainnet" / "miner-status.json",
        Path(__file__).resolve().parent.parent / "data-mainnet" / "miner-status.json",
        Path(__file__).resolve().parent / "data-mainnet" / "miner-status.json",
    ):
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
            if time.time() - float(data.get("updated") or 0) < 180:
                hashrate = float(data.get("hashrate") or 0)
                break
        except Exception:
            continue
    return {
        "running": True,
        "pid": pid,
        "cpu": cpu,
        "threads": threads,
        "address": miner.get("address"),
        "name": miner.get("name") or "miner",
        "hashrate": hashrate,
    }


def local_node_stats(runtime=None):
    runtime = runtime or detect_local_runtime()
    node = ensure_node_rpc(runtime.get("node") or {})
    cookie = node.get("cookie")
    rpcport = node.get("rpcport") or 8332
    info = _rpc(rpcport, cookie, "getblockchaininfo")
    if not info:
        return None
    peers = _rpc(rpcport, cookie, "getconnectioncount")
    mining = _rpc(rpcport, cookie, "getmininginfo") or {}
    hashrate = mining.get("localhashps") or _rpc(rpcport, cookie, "getnetworkhashps", [120])
    mempool = _rpc(rpcport, cookie, "getmempoolinfo") or {}
    return {
        "chain": info.get("chain", "main"),
        "height": info.get("blocks"),
        "bestblockhash": info.get("bestblockhash"),
        "difficulty": info.get("difficulty"),
        "supply": info.get("supply"),
        "connections": peers if peers is not None else info.get("connections"),
        "hashrate": hashrate or 0,
        "mempool": mempool.get("size", 0),
        "source": "local-node",
        "rpcport": rpcport,
        "cookie_ok": True,
    }


def local_pool_stats(address=None, runtime=None):
    runtime = runtime or detect_local_runtime()
    node = ensure_node_rpc(runtime.get("node") or {})
    cookie = node.get("cookie")
    rpcport = node.get("rpcport") or 8332
    if not cookie:
        return None
    params = [address] if address else []
    info = _rpc(rpcport, cookie, "poolinfo", params)
    return info if isinstance(info, dict) else None


def ensure_firewall(api_port=8787):
    if os.name != "nt":
        return
    rules = (
        ("ALPHA Node Agent API", "TCP", str(api_port)),
        ("ALPHA Node Agent Discovery", "UDP", str(BEACON_PORT)),
    )
    for name, proto, port in rules:
        try:
            import subprocess
            subprocess.run(
                ["netsh", "advfirewall", "firewall", "add", "rule",
                 f"name={name}", "dir=in", "action=allow",
                 f"protocol={proto}", f"localport={port}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=8, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass


class PairingService:
    """On-screen code + Allow/Deny requests from nearby devices."""

    def __init__(self):
        self.code = f"{secrets.randbelow(1000000):06d}"
        self.code_expires = time.time() + CODE_TTL_SEC
        self._lock = threading.Lock()
        self._pending = {}
        self.on_request = None
        self._code_fails = []

    def refresh_code(self):
        with self._lock:
            if time.time() >= self.code_expires:
                self.code = f"{secrets.randbelow(1000000):06d}"
                self.code_expires = time.time() + CODE_TTL_SEC
            return self.code, int(self.code_expires - time.time())

    def check_code(self, code):
        now = time.time()
        self._code_fails = [t for t in self._code_fails if now - t < 60]
        if len(self._code_fails) >= 8:
            return False
        self.refresh_code()
        ok = secrets.compare_digest(str(code or "").strip(), self.code)
        if not ok:
            self._code_fails.append(now)
        return ok

    def begin_request(self, from_name, from_ip):
        nonce = secrets.token_hex(8)
        event = threading.Event()
        with self._lock:
            self._pending[nonce] = {
                "event": event, "allowed": False,
                "from_name": from_name or "device",
                "from_ip": from_ip or "",
            }
        if self.on_request:
            try:
                self.on_request(nonce, from_name or "device", from_ip or "")
            except Exception:
                pass
        event.wait(PAIR_WAIT_SEC)
        with self._lock:
            item = self._pending.pop(nonce, None)
        return bool(item and item.get("allowed"))

    def decide(self, nonce, allowed):
        with self._lock:
            item = self._pending.get(nonce)
            if not item:
                return False
            item["allowed"] = bool(allowed)
            item["event"].set()
            return True


class DiscoveryService:
    """UDP beacon so other agents on the same LAN can find this PC."""

    def __init__(self, payload_fn):
        self.payload_fn = payload_fn
        self._stop = threading.Event()
        self.nearby = {}
        self._lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._announce, daemon=True).start()

    def stop(self):
        self._stop.set()

    def snapshot(self):
        now = time.time()
        with self._lock:
            stale = [k for k, v in self.nearby.items() if now - v["seen"] > 12]
            for k in stale:
                self.nearby.pop(k, None)
            return list(self.nearby.values())

    def _announce(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while not self._stop.is_set():
            try:
                payload = self.payload_fn() or {}
                payload.update({"magic": BEACON_MAGIC, "ts": int(time.time())})
                sock.sendto(json.dumps(payload).encode(),
                            ("255.255.255.255", BEACON_PORT))
            except Exception:
                pass
            self._stop.wait(3)

    def _listen(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", BEACON_PORT))
        except OSError:
            return
        sock.settimeout(1.0)
        my_id = None
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
                msg = json.loads(data.decode("utf-8"))
            except Exception:
                continue
            if msg.get("magic") != BEACON_MAGIC:
                continue
            aid = msg.get("agent_id")
            if not aid:
                continue
            try:
                my_id = (self.payload_fn() or {}).get("agent_id")
            except Exception:
                my_id = None
            if aid == my_id:
                continue
            msg["ip"] = addr[0]
            msg["seen"] = time.time()
            with self._lock:
                self.nearby[aid] = msg
