"""ALPHA Agent — relay client, alerts, autostart.

Relay: outbound TCP to a rendezvous server (NAT traversal, no port
forwarding). This machine registers as an "agent" and answers hub
requests; the same process can act as a "hub" to reach paired agents.

Alerts: watches module up/down transitions, fires webhook + UI events.
Autostart: Windows registry Run key so the agent launches on boot.
"""

import json
import os
import queue
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

from agent_core import (MODULES, MODULE_TITLES, get_secret, set_secret,
                        save_config, load_secrets, save_secrets)

BASE_DIR = Path(__file__).resolve().parent


# ===================== relay connection =====================

class RelayConn:
    """Persistent outbound TCP connection to the relay server."""

    def __init__(self, host, port, secret, role, my_id, name="", on_msg=None):
        self.host, self.port, self.secret = host, int(port), secret
        self.role, self.my_id, self.name = role, my_id, name
        self.on_msg = on_msg or (lambda m: None)
        self._sock = None
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self.connected = False

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        backoff = 2
        while not self._stop.is_set():
            try:
                s = socket.create_connection((self.host, self.port), timeout=15)
                hello = {"hello": self.role, "id": self.my_id,
                         "name": self.name, "secret": self.secret}
                s.sendall((json.dumps(hello) + "\n").encode())
                buf = b""
                while b"\n" not in buf:
                    chunk = s.recv(4096)
                    if not chunk:
                        raise ConnectionError("relay closed")
                    buf += chunk
                ack = json.loads(buf.split(b"\n", 1)[0].decode())
                if not ack.get("ok"):
                    raise ConnectionError(str(ack))
                self._sock = s
                self.connected = True
                backoff = 2
                data = buf.split(b"\n", 1)[1]
                while not self._stop.is_set():
                    while b"\n" not in data:
                        chunk = s.recv(65536)
                        if not chunk:
                            raise ConnectionError("relay closed")
                        data += chunk
                    line, data = data.split(b"\n", 1)
                    try:
                        msg = json.loads(line.decode())
                    except Exception:
                        continue
                    try:
                        self.on_msg(msg)
                    except Exception:
                        pass
            except Exception:
                self.connected = False
                self._sock = None
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)

    def send(self, obj):
        if not self._sock:
            return False
        try:
            with self._send_lock:
                self._sock.sendall((json.dumps(obj) + "\n").encode())
            return True
        except Exception:
            self.connected = False
            return False

    def close(self):
        self._stop.set()
        try:
            if self._sock:
                self._sock.close()
        except Exception:
            pass


# ===================== agent identity =====================

def agent_id(cfg):
    aid = cfg.get("agent_id") or ""
    if not aid:
        import secrets as _s
        aid = "ag_" + _s.token_hex(8)
        cfg["agent_id"] = aid
        save_config(cfg)
    return aid


def relay_cfg(cfg):
    r = cfg.get("relay", {})
    return {"enabled": bool(r.get("enabled", True)),
            "host": r.get("host", ""), "port": r.get("port", 8788)}


def relay_secret():
    return get_secret("relay_secret", "")


def ensure_relay_secret():
    """Downloaded agents have no secrets file. Load the bundled relay key."""
    sec = relay_secret()
    if sec:
        return sec
    import sys
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(getattr(sys, "_MEIPASS", "")) / "relay.secret")
        candidates.append(Path(sys.executable).resolve().parent / "relay.secret")
    candidates.append(Path(__file__).resolve().parent / "relay.secret")
    for path in candidates:
        try:
            val = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if val:
            set_relay_secret(val)
            return val
    return ""


def set_relay_secret(v):
    set_secret("relay_secret", v)


# ===================== agent role (this machine) =====================

_RELAY_AGENT = None


def start_relay_agent(cfg, backend, pairing=None):
    """Register THIS machine on the relay; answer hub status/ctl requests."""
    global _RELAY_AGENT
    rc = relay_cfg(cfg)
    sec = ensure_relay_secret()
    if not (rc["enabled"] and rc["host"] and sec):
        return None
    token = get_secret("api_token", "")

    def on_msg(msg):
        req = msg.get("req")
        frm = msg.get("_from") or msg.get("to")
        op = msg.get("op")
        if op == "pair-code":
            if pairing is None or not pairing.check_code(msg.get("code")):
                _RELAY_AGENT.send({"to": frm, "req": req, "ok": False,
                                   "error": "wrong or expired pairing code"})
                return
            _RELAY_AGENT.send({
                "to": frm, "req": req, "ok": True,
                "data": {
                    "token": token,
                    "agent_id": agent_id(cfg),
                    "name": cfg.get("agent_name") or agent_id(cfg),
                },
            })
            return
        if msg.get("token") != token:
            _RELAY_AGENT.send({"to": frm, "req": req, "ok": False,
                               "error": "bad token"})
            return
        try:
            if op == "info":
                data = {"name": cfg.get("agent_name") or agent_id(cfg),
                        "version": "1.0.0", "mode": backend.mode,
                        "modules": list(MODULES), "agent_id": agent_id(cfg)}
            elif op == "status":
                backend.attach_local_if_running()
                data = {"modules": backend.all_status(),
                        "metrics": {m: backend.module_metrics(m)
                                    for m in MODULES},
                        "network": backend.network_stats(),
                        "pool": backend.pool_stats(),
                        "host": backend.host_metrics()}
            elif op == "ctl":
                module = str(msg.get("module", ""))
                action = str(msg.get("action", ""))
                if module not in MODULES or action not in ("start", "stop", "restart"):
                    raise ValueError("invalid module/action")
                ok, m = backend.action(module, action)
                data = {"ok": bool(ok), "message": str(m)}
            else:
                raise ValueError("unknown op")
            _RELAY_AGENT.send({"to": frm, "req": req, "ok": True, "data": data})
        except Exception as e:
            _RELAY_AGENT.send({"to": frm, "req": req, "ok": False,
                               "error": str(e)})

    _RELAY_AGENT = RelayConn(rc["host"], rc["port"], sec, "agent",
                             agent_id(cfg),
                             name=cfg.get("agent_name") or "agent",
                             on_msg=on_msg)
    _RELAY_AGENT.start()
    return _RELAY_AGENT


# ===================== hub role (reach other agents) =====================

_RELAY_HUB = None
_HUB_PENDING = {}
_HUB_SEQ = [0]
_HUB_LOCK = threading.Lock()


def _hub_conn(cfg):
    global _RELAY_HUB
    rc = relay_cfg(cfg)
    sec = ensure_relay_secret()
    if not (rc["enabled"] and rc["host"] and sec):
        return None
    if _RELAY_HUB and _RELAY_HUB.connected:
        return _RELAY_HUB
    if _RELAY_HUB is None:
        def on_msg(msg):
            req = msg.get("req")
            with _HUB_LOCK:
                q = _HUB_PENDING.get(req)
            if q is not None:
                q.put(msg)
        _RELAY_HUB = RelayConn(rc["host"], rc["port"], sec, "hub",
                               agent_id(cfg) + "_hub", name="hub",
                               on_msg=on_msg)
        _RELAY_HUB.start()
    # wait briefly for connect
    for _ in range(30):
        if _RELAY_HUB.connected:
            return _RELAY_HUB
        time.sleep(0.2)
    return _RELAY_HUB if _RELAY_HUB.connected else None


def relay_request(cfg, target_agent_id, payload, timeout=25):
    conn = _hub_conn(cfg)
    if not conn:
        return None, "relay not connected"
    with _HUB_LOCK:
        _HUB_SEQ[0] += 1
        req = _HUB_SEQ[0]
        q = queue.Queue()
        _HUB_PENDING[req] = q
    payload = dict(payload)
    payload.update({"to": target_agent_id, "req": req})
    if not conn.send(payload):
        with _HUB_LOCK:
            _HUB_PENDING.pop(req, None)
        return None, "relay send failed"
    try:
        msg = q.get(timeout=timeout)
    except Exception:
        msg = None
    finally:
        with _HUB_LOCK:
            _HUB_PENDING.pop(req, None)
    if msg is None:
        return None, "timeout — agent offline?"
    if not msg.get("ok"):
        return None, msg.get("error", "agent error")
    return msg.get("data"), None


# ===================== unified paired-device calls =====================

def entry_status(cfg, entry):
    from agent_core import PairedAgentClient
    if entry.get("relay"):
        data, err = relay_request(cfg, entry["agent_id"],
                                  {"op": "status", "token": entry["token"]})
        return {"error": err} if err else (data or {"error": "empty reply"})
    try:
        return PairedAgentClient(entry["baseUrl"], entry["token"]).status()
    except Exception as e:
        return {"error": str(e)}


def entry_control(cfg, entry, module, action):
    from agent_core import PairedAgentClient
    if entry.get("relay"):
        data, err = relay_request(
            cfg, entry["agent_id"],
            {"op": "ctl", "module": module, "action": action,
             "token": entry["token"]}, timeout=40)
        if err:
            return {"ok": False, "message": err}
        return data or {"ok": False, "message": "empty reply"}
    try:
        return PairedAgentClient(entry["baseUrl"], entry["token"]).control(
            module, action)
    except Exception as e:
        return {"ok": False, "message": str(e)}


def relay_pair_code(cfg, target_agent_id, code, timeout=20):
    """Pair with a remote agent using its Agent ID and on-screen code."""
    return relay_request(
        cfg, target_agent_id,
        {"op": "pair-code", "code": str(code or "").strip()},
        timeout=timeout)


def entry_info(cfg, entry):
    from agent_core import PairedAgentClient
    if entry.get("relay"):
        data, err = relay_request(cfg, entry["agent_id"],
                                  {"op": "info", "token": entry["token"]},
                                  timeout=15)
        return data, err
    try:
        return PairedAgentClient(entry["baseUrl"], entry["token"]).info(), None
    except Exception as e:
        return None, str(e)


# ===================== alerts =====================

class AlertWatcher:
    def __init__(self, cooldown=300):
        self.prev = {}
        self.last_sent = {}
        self.cooldown = cooldown
        self.events = []

    def observe(self, statuses):
        now = time.time()
        alerts = []
        for m, st in statuses.items():
            active = bool(st.get("active"))
            reachable = st.get("reachable", True)
            was = self.prev.get(m)
            self.prev[m] = (active, reachable)
            down = (not active) or (not reachable)
            if was is not None and was[0] and down:
                if now - self.last_sent.get(m, 0) > self.cooldown:
                    self.last_sent[m] = now
                    msg = f"{MODULE_TITLES.get(m, m)} went DOWN"
                    self.events.append((time.strftime("%H:%M:%S"), msg))
                    self.events = self.events[-50:]
                    alerts.append(msg)
            elif was is not None and (not was[0]) and active:
                msg = f"{MODULE_TITLES.get(m, m)} recovered"
                self.events.append((time.strftime("%H:%M:%S"), msg))
                self.events = self.events[-50:]
                alerts.append(msg)
        return alerts


def send_webhook(url, text, timeout=10):
    try:
        req = urllib.request.Request(
            url, data=json.dumps({"text": text}).encode(), method="POST",
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=timeout).read()
        return True
    except Exception:
        return False


# ===================== autostart (Windows) =====================

def autostart_enabled():
    if os.name != "nt":
        return False
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run")
        try:
            winreg.QueryValueEx(key, "ALPHA Node Agent")
            return True
        except Exception:
            return False
        finally:
            winreg.CloseKey(key)
    except Exception:
        return False


def set_autostart(enabled):
    if os.name != "nt":
        return False, "autostart supported on Windows only"
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_ALL_ACCESS)
        try:
            if enabled:
                if getattr(sys, "frozen", False):
                    target = f'"{sys.executable}"'
                else:
                    target = (f'"{sys.executable}" '
                              f'"{BASE_DIR / "alpha_agent.py"}"')
                winreg.SetValueEx(key, "ALPHA Node Agent", 0,
                                  winreg.REG_SZ, target)
            else:
                try:
                    winreg.DeleteValue(key, "ALPHA Node Agent")
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)
        return True, "ok"
    except Exception as e:
        return False, str(e)
