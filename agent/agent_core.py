"""ALPHA Universal Node Agent — core backend.

Manages four modules independently: Node, Miner, Validator, Web.
Two control modes:
  - "remote": drive systemd --user services over SSH (VPS deployment)
  - "local":  spawn/manage local python processes (alphad.py, stratum_miner.py)

All status comes from real sources: public REST API, SSH service state,
local process state, psutil telemetry. Nothing is simulated.
"""

import json
import os
import queue
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import sys

if getattr(sys, "frozen", False):
    # PyInstaller bundle: keep config next to the exe, not inside _MEIPASS
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
SECRETS_PATH = BASE_DIR / "secrets.json"   # gitignored — tokens live here

MODULES = ("node", "miner", "validator", "web")
MODULE_TITLES = {
    "node": "Full Node",
    "miner": "Mining Engine",
    "validator": "Validator",
    "web": "Website/API",
}

DEFAULT_CONFIG = {
    "mode": "local",                # local = this PC; remote = VPS over SSH
    "api_base": "https://alphacoin.network",
    "api_port": 8787,               # device-facing agent API port
    "refresh_ms": 3000,
    "agent_id": "",                 # stable id for relay pairing (generated)
    "agent_name": "",               # shown to hubs
    "relay": {"enabled": True, "host": "68.178.163.58", "port": 8788},
    "autostart_modules": False,     # start node/miner/validator/web on launch
    "alerts": {"enabled": True, "cooldown_sec": 300},
    "auto_restart": True,
    "remote": {
        "ssh_host": "68.178.163.58",
        "ssh_port": 22,
        "ssh_user": "alphabetin",
        "ssh_key": "",               # path to private key; empty = agent default
        "code_dir": "~/alpha-v2",
        "unit_prefix": "alpha-",    # services resolved via SERVICES below
        "services": {
            "node": "alpha-mainnet.service",
            "miner": "alpha-mainnet-miner.service",
            "validator": "alpha-validator.service",
            "web": "alphaweb-v2.service",
        },
        "validator_datadir": "~/alpha-validator-data",
        "validator_rpcport": 8342,
    },
    "local": {
        "repo_dir": str(BASE_DIR.parent),
        "python": "python",
        "node_args": ["--chain", "main"],
        "miner_args": ["--threads", "0"],   # 0 = auto (cpu count)
        "miner_password_env": "ALPHA_STRATUM_PASSWORD",
        "validator_port": 8343,
        "validator_rpcport": 8342,
    },
}


def _http_post_json(url, payload, token=None, timeout=15):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "User-Agent": "alpha-agent/1.0",
                 **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class PairedAgentClient:
    """Client for a remote ALPHA Node Agent's device API (:8787)."""

    def __init__(self, base_url, token):
        self.base = base_url.rstrip("/")
        self.token = token

    def _get(self, path, timeout=12):
        req = urllib.request.Request(
            self.base + path,
            headers={"Authorization": f"Bearer {self.token}",
                     "User-Agent": "alpha-agent-hub/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def info(self):
        return self._get("/api/agent/info", timeout=8)

    def status(self):
        return self._get("/api/agent/status", timeout=20)

    def control(self, module, action):
        return _http_post_json(self.base + "/api/agent/control",
                               {"module": module, "action": action},
                               token=self.token, timeout=30)


def paired_agents(cfg):
    """Paired agents live in secrets.json (they contain bearer tokens)."""
    return load_secrets().get("paired_agents", [])


def _save_paired(lst):
    d = load_secrets()
    d["paired_agents"] = lst
    save_secrets(d)


def add_paired_agent(cfg, name, base_url=None, token=None, agent_id=None):
    lst = list(paired_agents(cfg))
    entry = {"id": f"a{int(time.time()*1000)}", "name": name or "device",
             "token": token}
    if agent_id:                       # relay-paired
        entry["relay"] = True
        entry["agent_id"] = agent_id
    else:                              # direct URL-paired
        entry["baseUrl"] = (base_url or "").rstrip("/")
    lst.append(entry)
    _save_paired(lst)
    return entry


def remove_paired_agent(cfg, agent_id):
    _save_paired([a for a in paired_agents(cfg) if a.get("id") != agent_id])


def load_secrets():
    try:
        return json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_secrets(d):
    SECRETS_PATH.write_text(json.dumps(d, indent=2), encoding="utf-8")


def get_secret(key, default=""):
    return load_secrets().get(key, default)


def set_secret(key, value):
    d = load_secrets()
    d[key] = value
    save_secrets(d)


def load_config():
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    else:
        cfg = {}
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    _deep_merge(merged, cfg)
    return merged


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v


def _http_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "alpha-agent/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_code(url, timeout=10):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "alpha-agent/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except Exception:
        return 0


class RemoteController:
    """SSH (paramiko) control of systemd --user services on the VPS."""

    def __init__(self, cfg):
        self.cfg = cfg["remote"]
        self._client = None
        self._lock = threading.Lock()

    def _connect(self):
        if self._client is not None:
            try:
                self._client.get_transport().is_active()
                return self._client
            except Exception:
                self._client = None
        import paramiko
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(hostname=self.cfg["ssh_host"], port=self.cfg.get("ssh_port", 22),
                      username=self.cfg["ssh_user"], timeout=15,
                      allow_agent=True, look_for_keys=True)
        key = self.cfg.get("ssh_key") or ""
        if key:
            kwargs["key_filename"] = os.path.expanduser(key)
        c.connect(**kwargs)
        self._client = c
        return c

    def exec(self, cmd, timeout=30):
        with self._lock:
            try:
                c = self._connect()
            except Exception as e:
                return None, f"SSH connect failed: {e}"
        try:
            _, out, err = c.exec_command(cmd, timeout=timeout)
            o = out.read().decode("utf-8", "replace")
            e = err.read().decode("utf-8", "replace")
            rc = out.channel.recv_exit_status()
            return (o.strip(), rc) if rc == 0 else (o.strip() + "\n" + e.strip(), rc)
        except Exception as ex:
            return None, str(ex)

    def service_state(self, module):
        svc = self.cfg["services"][module]
        out, rc = self.exec(
            f"systemctl --user show {svc} -p ActiveState,SubState,"
            f"ExecMainPID,ActiveEnterTimestamp,ExecMainStatus", timeout=20)
        if out is None:
            return {"module": module, "service": svc, "reachable": False,
                    "active": False, "detail": out if isinstance(out, str) else "ssh error"}
        d = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                d[k] = v
        return {"module": module, "service": svc, "reachable": True,
                "active": d.get("ActiveState") == "active",
                "substate": d.get("SubState", ""),
                "pid": int(d.get("ExecMainPID") or 0),
                "since": d.get("ActiveEnterTimestamp", ""),
                "exit_status": d.get("ExecMainStatus", "")}

    def service_action(self, module, action):
        svc = self.cfg["services"][module]
        return self.exec(f"systemctl --user {action} {svc}", timeout=30)

    def logs(self, module, n=80):
        svc = self.cfg["services"][module]
        out, _ = self.exec(
            f"journalctl --user -u {svc} -n {n} --no-pager -o cat", timeout=20)
        return out or ""

    def rpc(self, cli_args, timeout=30):
        """Run alpha_cli.py on the VPS against localhost RPC."""
        cd = self.cfg["code_dir"]
        return self.exec(
            f"cd {cd} && python3 alpha_cli.py {cli_args}", timeout=timeout)

    def host_stats(self):
        """CPU/RAM/disk of the remote host."""
        out, _ = self.exec(
            "echo CPU:$(top -bn1 | grep 'Cpu(s)' | awk '{print $2}') ; "
            "free -m | awk '/Mem:/{printf \"MEM:%s:%s\\n\",$3,$2}' ; "
            "df -m / | awk 'NR==2{printf \"DISK:%s:%s\\n\",$3,$2}' ; "
            "uptime -p", timeout=20)
        res = {}
        if out:
            for tok in out.replace("\n", " ").split():
                if tok.startswith("MEM:"):
                    _, used, total = tok.split(":")
                    res["ram_used_mb"], res["ram_total_mb"] = int(used), int(total)
                elif tok.startswith("DISK:"):
                    _, used, total = tok.split(":")
                    res["disk_used_mb"], res["disk_total_mb"] = int(used), int(total)
            if "CPU:" in out:
                try:
                    res["cpu_pct"] = float(out.split("CPU:")[1].split()[0])
                except Exception:
                    pass
            if "up " in out:
                res["uptime"] = out.split("up ", 1)[1].strip().split(",")[0]
        return res

    def close(self):
        try:
            if self._client:
                self._client.close()
        except Exception:
            pass
        self._client = None


class LocalController:
    """Spawn and manage local python processes."""

    LAUNCH = {
        "node": ["alphad.py", "--stratum"],
        "miner": ["stratum_miner.py"],
        "validator": ["alphad.py", "--port", "8343", "--rpcport", "8342",
                      "--datadir", "data-validator"],
        "web": ["alphaweb.py"],
    }

    def __init__(self, cfg):
        self.cfg = cfg["local"]
        self.repo = Path(self.cfg["repo_dir"])
        self.procs = {}          # module -> dict(proc, started, log_queue)
        self.attached = {}       # module -> existing pid the agent did not start
        self._lock = threading.Lock()
        self.refresh_attached()

    def refresh_attached(self):
        """Pick up node/miner processes that were started outside the agent."""
        try:
            from agent_detect import detect_local_runtime
            runtime = detect_local_runtime()
        except Exception:
            return
        with self._lock:
            for module, item in runtime.items():
                if not item:
                    continue
                owned = self.procs.get(module)
                if owned and owned["proc"].poll() is None:
                    continue
                pid = int(item.get("pid") or 0)
                if pid and not self._pid_alive(pid):
                    continue
                self.attached[module] = {
                    "pid": pid,
                    "started": time.strftime("%H:%M:%S"),
                    "cwd": item.get("cwd") or "",
                    "datadir": item.get("datadir"),
                    "rpcport": item.get("rpcport"),
                    "cookie": item.get("cookie"),
                }
            for module in list(self.attached):
                pid = int(self.attached[module].get("pid") or 0)
                if pid and not self._pid_alive(pid):
                    # Keep the attach if the host node is still listening.
                    if module == "node":
                        try:
                            from agent_detect import _port_open
                            if _port_open(self.attached[module].get("rpcport") or 8332):
                                continue
                        except Exception:
                            pass
                    self.attached.pop(module, None)

    @staticmethod
    def _pid_alive(pid):
        try:
            import psutil
            if not psutil.pid_exists(pid):
                return False
            proc = psutil.Process(pid)
            try:
                return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
            except (psutil.AccessDenied, psutil.Error):
                # The node is owned by this PC. A permission error is not a stop.
                return True
        except Exception:
            return False

    def _spec(self, module):
        py = self.cfg.get("python", "python")
        args = list(self.LAUNCH[module])
        base = [py] + args
        if module == "miner":
            base += self.cfg.get("miner_args", [])
        if module == "node":
            base += self.cfg.get("node_args", [])
        return base

    def status(self, module):
        self.refresh_attached()
        with self._lock:
            p = self.procs.get(module)
            attached = self.attached.get(module)
        if p:
            proc = p["proc"]
            alive = proc.poll() is None
            return {"module": module, "reachable": True, "active": alive,
                    "substate": "running" if alive else f"exited({proc.returncode})",
                    "pid": proc.pid if alive else 0,
                    "since": p["started"], "attached": False}
        if attached:
            pid = int(attached.get("pid") or 0)
            alive = self._pid_alive(pid) if pid else True
            return {"module": module, "reachable": True, "active": alive,
                    "substate": "running (already started)" if alive else "stopped",
                    "pid": pid if alive else 0,
                    "since": attached.get("started", ""),
                    "attached": True}
        return {"module": module, "reachable": True, "active": False,
                "substate": "stopped", "pid": 0, "since": ""}

    def _reader(self, module, stream):
        q = self.procs[module]["log_queue"]
        try:
            for line in iter(stream.readline, ""):
                q.put(line.rstrip("\n"))
        except Exception:
            pass

    def start(self, module):
        self.refresh_attached()
        with self._lock:
            p = self.procs.get(module)
            if p and p["proc"].poll() is None:
                return True, "already running"
            attached = self.attached.get(module)
            if attached and (not attached.get("pid") or self._pid_alive(attached["pid"])):
                return True, "already running"
            cmd = self._spec(module)
            try:
                proc = subprocess.Popen(
                    cmd, cwd=str(self.repo),
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, text=True, bufsize=1,
                    creationflags=(subprocess.CREATE_NO_WINDOW
                                   if os.name == "nt" else 0))
            except Exception as e:
                return False, str(e)
            import queue as _q
            lq = _q.Queue(maxsize=2000)
            self.procs[module] = {"proc": proc, "started": time.strftime("%H:%M:%S"),
                                  "log_queue": lq}
            threading.Thread(target=self._reader, args=(module, proc.stdout),
                             daemon=True).start()
            return True, "started"

    def stop(self, module, timeout=15):
        with self._lock:
            p = self.procs.get(module)
            attached = self.attached.get(module)
        if p:
            proc = p["proc"]
            if proc.poll() is not None:
                return True, "already stopped"
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            return True, "stopped"
        if attached and attached.get("pid"):
            try:
                import psutil
                proc = psutil.Process(int(attached["pid"]))
                proc.terminate()
                try:
                    proc.wait(timeout=timeout)
                except Exception:
                    proc.kill()
                with self._lock:
                    self.attached.pop(module, None)
                return True, "stopped"
            except Exception as e:
                return False, str(e)
        return True, "not running"

    def logs(self, module, n=80):
        with self._lock:
            p = self.procs.get(module)
        if not p:
            with self._lock:
                attached = self.attached.get(module)
            if attached:
                return ("Attached to a process that was already running.\n"
                        "Live logs stay in the original node/miner window.")
            return ""
        lines = []
        q = p["log_queue"]
        # drain without losing history is not possible from Queue alone;
        # drain current backlog for display
        tmp = []
        while not q.empty():
            try:
                tmp.append(q.get_nowait())
            except Exception:
                break
        # put them back so history isn't lost
        for ln in tmp:
            try:
                q.put_nowait(ln)
            except Exception:
                pass
        return "\n".join(tmp[-n:])

    def close_all(self):
        # Only stop processes this agent started. A node/miner that was
        # already running must keep hashing after the agent window closes.
        for m in MODULES:
            with self._lock:
                owned = m in self.procs
            if owned:
                self.stop(m)


class AgentBackend:
    """Unified interface used by the GUI."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["mode"]
        self.remote = RemoteController(cfg) if self.mode == "remote" else None
        # This PC always has a local controller so a running node can attach
        # even when the saved mode is still remote.
        self.local = LocalController(cfg)
        self.auto_restart = cfg.get("auto_restart", True)
        self._restart_counts = {m: 0 for m in MODULES}
        self._events = queue.Queue()
        self._cache = {}

    def _cached(self, key, ttl, fn):
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        val = fn()
        self._cache[key] = (now, val)
        return val

    def use_local(self):
        """Control this PC. Never stops a node that is already running."""
        self.mode = "local"
        self.cfg["mode"] = "local"
        if self.local is None:
            self.local = LocalController(self.cfg)
        self.local.refresh_attached()
        return self.local

    def attach_local_if_running(self):
        try:
            from agent_detect import detect_local_runtime
            runtime = detect_local_runtime()
        except Exception:
            runtime = {}
        if runtime.get("node") or runtime.get("miner"):
            self.use_local()
            return runtime
        if self.local:
            self.local.refresh_attached()
        return runtime

    # ---- status ------------------------------------------------------
    def module_status(self, module):
        if self.mode == "remote" and self.remote:
            return self.remote.service_state(module)
        return self.local.status(module)

    def all_status(self):
        self.attach_local_if_running()
        out = {}
        for m in MODULES:
            try:
                out[m] = self.module_status(m)
            except Exception as e:
                out[m] = {"module": m, "reachable": False, "active": False,
                          "detail": str(e)}
        return out

    # ---- control ------------------------------------------------------
    def action(self, module, action):
        if self.mode == "remote" and self.remote:
            return self.remote.service_action(module, action)
        if action == "start":
            return self.local.start(module)
        if action == "stop":
            return self.local.stop(module)
        if action == "restart":
            self.local.stop(module)
            time.sleep(1)
            return self.local.start(module)
        return False, "unknown action"

    def action_all(self, action):
        results = {}
        for m in MODULES:
            try:
                results[m] = self.action(m, action)
            except Exception as e:
                results[m] = (False, str(e))
        return results

    # ---- metrics ------------------------------------------------------
    def network_stats(self):
        def load():
            self.attach_local_if_running()
            if self.mode == "local" or (self.local and self.local.attached.get("node")):
                try:
                    from agent_detect import local_node_stats
                    local = local_node_stats()
                    if local:
                        return local
                except Exception:
                    pass
            base = self.cfg["api_base"].rstrip("/")
            try:
                return _http_json(f"{base}/api/stats", timeout=8)
            except Exception as e:
                return {"error": str(e)}
        return self._cached("network", 3, load)

    def pool_stats(self, address=None):
        def load():
            if self.mode == "local" or (self.local and self.local.attached.get("node")):
                try:
                    from agent_detect import local_pool_stats
                    local = local_pool_stats(address)
                    if local:
                        return local
                except Exception:
                    pass
            base = self.cfg["api_base"].rstrip("/")
            url = f"{base}/api/poolinfo"
            if address:
                url += "?address=" + address
            try:
                return _http_json(url, timeout=8)
            except Exception as e:
                return {"error": str(e)}
        return self._cached("pool:" + str(address or ""), 4, load)

    def pos_stats(self):
        def load():
            base = self.cfg["api_base"].rstrip("/")
            try:
                return _http_json(f"{base}/api/pos", timeout=8)
            except Exception as e:
                return {"error": str(e)}
        return self._cached("pos", 6, load)

    def peers(self):
        base = self.cfg["api_base"].rstrip("/")
        try:
            return _http_json(f"{base}/api/peers", timeout=12)
        except Exception:
            return {"peers": []}

    def module_metrics(self, module):
        """Per-module live metrics dict (all real data)."""
        m = {}
        if module == "node":
            s = self.network_stats()
            if "error" not in s:
                m.update({"height": s.get("height"), "supply": s.get("supply"),
                          "difficulty": s.get("difficulty"),
                          "hashrate": s.get("hashrate"),
                          "connections": s.get("connections"),
                          "mempool": s.get("mempool")})
        elif module == "miner":
            local = {}
            try:
                from agent_detect import local_miner_stats
                local = local_miner_stats()
            except Exception:
                local = {}
            address = local.get("address")
            p = self.pool_stats(address)
            m.update({
                "running": bool(local.get("running")),
                "cpu": local.get("cpu"),
                "threads": local.get("threads"),
                "pid": local.get("pid") or 0,
                "address": address,
                "hashrate": local.get("hashrate"),
            })
            if not m.get("hashrate"):
                try:
                    from agent_detect import local_node_stats
                    stats = local_node_stats() or {}
                    if stats.get("hashrate"):
                        m["hashrate"] = stats.get("hashrate")
                except Exception:
                    pass
            if "error" not in p:
                m.update({"round_shares": p.get("round_shares_total"),
                          "miners": p.get("miners_in_round"),
                          "pending_alpha": p.get("pending_alpha"),
                          "vested_alpha": p.get("vested_alpha"),
                          "paid_alpha": (p.get("paid_total_sats") or 0) / 1e8,
                          "payout": p.get("payout_address") or address})
        elif module == "validator":
            p = self.pos_stats()
            if isinstance(p, dict) and "info" in p:
                i = p["info"]
                m.update({"enabled": i.get("enabled"),
                          "validators": i.get("validators"),
                          "finalized": i.get("finalized_count"),
                          "slashed": i.get("slashed"),
                          "rewards_sats": i.get("rewards_total_sats")})
            if self.mode == "remote":
                out, _ = self.remote.rpc(
                    f"--chain main --datadir {self.cfg['remote']['validator_datadir']} "
                    f"--rpcport {self.cfg['remote']['validator_rpcport']} posinfo",
                    timeout=30)
                if out:
                    try:
                        vi = json.loads(out[out.index("{"):])
                        m["v_height"] = vi.get("tip_height")
                        m["v_peers"] = vi.get("peers")
                    except Exception:
                        pass
        elif module == "web":
            code = _http_code(f"{self.cfg['api_base'].rstrip('/')}/", timeout=10)
            m["http_status"] = code
        return m

    def host_metrics(self):
        """Local machine telemetry (psutil) + remote host stats if remote."""
        res = {}
        try:
            import psutil
            res["local_cpu"] = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()
            res["local_ram_pct"] = vm.percent
            res["local_ram_used_gb"] = round(vm.used / 1e9, 1)
            res["local_ram_total_gb"] = round(vm.total / 1e9, 1)
            du = psutil.disk_usage(os.path.splitdrive(BASE_DIR)[0] + "\\"
                                   if os.name == "nt" else "/")
            res["local_disk_pct"] = du.percent
            net = psutil.net_io_counters()
            res["local_net_sent_mb"] = round(net.bytes_sent / 1e6, 1)
            res["local_net_recv_mb"] = round(net.bytes_recv / 1e6, 1)
        except Exception:
            pass
        if self.mode == "remote" and self.remote:
            try:
                res.update(self.remote.host_stats())
            except Exception:
                pass
        return res

    def logs(self, module, n=120):
        if self.mode == "remote" and self.remote:
            return self.remote.logs(module, n)
        return self.local.logs(module, n)

    def shutdown(self):
        if self.local:
            self.local.close_all()
        if self.remote:
            self.remote.close()

