"""ALPHA Node Agent — device-facing HTTP API.

Exposes real module status + control to paired devices (Android app).
Auth: bearer token generated per-install, stored in config.json.
Binds 0.0.0.0 so phones on LAN / tailnet can reach it — keep the token secret.

Endpoints:
  GET  /api/agent/info     -> {name, version, modules:[...]}
  GET  /api/agent/status   -> full live status + metrics (token required)
  POST /api/agent/control  -> {"module":"miner","action":"start|stop|restart"}
"""

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from agent_core import MODULES, MODULE_TITLES, get_secret, set_secret

AGENT_NAME = "ALPHA Node Agent"
AGENT_VERSION = "1.0.0"
DEFAULT_PORT = 8787


def ensure_token(cfg):
    tok = get_secret("api_token", "")
    if not tok:
        import secrets
        tok = secrets.token_urlsafe(24)
        set_secret("api_token", tok)
    return tok


class AgentAPI:
    def __init__(self, backend, cfg, port=None):
        self.backend = backend
        self.cfg = cfg
        self.token = ensure_token(cfg)
        self.port = int(port or cfg.get("api_port") or DEFAULT_PORT)
        self._httpd = None
        self._thread = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _auth(self):
                auth = self.headers.get("Authorization", "")
                if auth == f"Bearer {outer.token}":
                    return True
                q = parse_qs(urlparse(self.path).query)
                return q.get("token", [""])[0] == outer.token

            def _send(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.end_headers()

            def do_GET(self):
                path = urlparse(self.path).path.rstrip("/") or "/"
                if path == "/api/agent/info":
                    self._send({"name": AGENT_NAME, "version": AGENT_VERSION,
                                "mode": outer.backend.mode,
                                "modules": list(MODULES)})
                    return
                if not self._auth():
                    self._send({"error": "unauthorized"}, 401)
                    return
                if path == "/api/agent/status":
                    try:
                        status = outer.backend.all_status()
                        metrics = {m: outer.backend.module_metrics(m) for m in MODULES}
                        self._send({
                            "modules": status,
                            "metrics": metrics,
                            "network": outer.backend.network_stats(),
                            "pool": outer.backend.pool_stats(),
                            "pos": outer.backend.pos_stats(),
                            "host": outer.backend.host_metrics(),
                        })
                    except Exception as e:
                        self._send({"error": str(e)}, 500)
                    return
                self._send({"error": "not found"}, 404)

            def do_POST(self):
                path = urlparse(self.path).path.rstrip("/") or "/"
                if not self._auth():
                    self._send({"error": "unauthorized"}, 401)
                    return
                if path != "/api/agent/control":
                    self._send({"error": "not found"}, 404)
                    return
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(min(n, 65536)).decode() or "{}")
                except Exception:
                    self._send({"error": "bad request"}, 400)
                    return
                module = str(body.get("module", ""))
                action = str(body.get("action", ""))
                if module not in MODULES or action not in ("start", "stop", "restart"):
                    self._send({"error": "invalid module/action"}, 400)
                    return
                try:
                    ok, msg = outer.backend.action(module, action)
                    self._send({"ok": bool(ok), "message": str(msg)})
                except Exception as e:
                    self._send({"error": str(e)}, 500)

        self._httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        self._httpd.daemon_threads = True

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        daemon=True)
        self._thread.start()

    def stop(self):
        try:
            if self._httpd:
                self._httpd.shutdown()
        except Exception:
            pass

    @property
    def url(self):
        return f"http://<this-pc>:{self.port}"
