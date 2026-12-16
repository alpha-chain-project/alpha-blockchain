"""ALPHA Agent Relay — rendezvous server for NAT traversal.

Every agent connects OUTBOUND to this relay (no port forwarding needed).
Agents register as "agent" role; hubs register as "hub" role. The relay
only routes opaque JSON frames between them — end-to-end auth stays with
the per-agent API token inside the payloads.

Protocol (newline-delimited JSON over TCP):

  client -> {"hello":"agent"|"hub", "id": "<agent-id>", "name": "...", "secret": "..."}
  hub     -> {"to":"<agent-id>", "kind":"status"|"ctl", ...}
  agent   -> {"to":"<hub-id>",  "kind":"status_resp"|"ctl_resp", ...}
  relay   -> forwards frames between matching roles

Run:  python relay.py [--port 8788] [--secret <shared-secret>]
Env:  RELAY_SECRET (required in production)
"""

import argparse
import json
import os
import socket
import threading
import time

AGENTS = {}   # agent_id -> socket
HUBS = {}     # hub_id   -> socket
LOCK = threading.Lock()
SECRET = os.environ.get("RELAY_SECRET", "")
MAX_LINE = 1024 * 256


def send(sock, obj):
    try:
        sock.sendall((json.dumps(obj) + "\n").encode())
        return True
    except Exception:
        return False


def drop(sock):
    with LOCK:
        for d, k in ((AGENTS, "agent"), (HUBS, "hub")):
            for key in [k2 for k2, v in d.items() if v is sock]:
                del d[key]


def handle(conn, addr):
    conn.settimeout(120)
    f = conn.makefile("r", encoding="utf-8", errors="replace")
    role = None
    my_id = None
    try:
        line = f.readline(MAX_LINE)
        hello = json.loads(line)
        if hello.get("secret") != SECRET or SECRET == "":
            send(conn, {"error": "bad secret"})
            return
        role = hello.get("hello")
        my_id = str(hello.get("id") or "")[:64]
        if role == "agent" and my_id:
            with LOCK:
                old = AGENTS.get(my_id)
                AGENTS[my_id] = conn
            if old:
                try:
                    old.close()
                except Exception:
                    pass
            send(conn, {"ok": True, "role": "agent", "id": my_id})
        elif role == "hub" and my_id:
            with LOCK:
                HUBS[my_id] = conn
            send(conn, {"ok": True, "role": "hub", "id": my_id})
        else:
            send(conn, {"error": "bad hello"})
            return

        for line in f:
            if len(line) > MAX_LINE:
                break
            try:
                msg = json.loads(line)
            except Exception:
                continue
            target = msg.get("to")
            # route: hub->agent or agent->hub
            with LOCK:
                if role == "hub" and target in AGENTS:
                    dst = AGENTS[target]
                elif role == "agent" and target in HUBS:
                    dst = HUBS[target]
                else:
                    dst = None
            if dst is None:
                send(conn, {"error": "unreachable", "to": target})
                continue
            msg["_from"] = my_id
            if not send(dst, msg):
                with LOCK:
                    for d in (AGENTS, HUBS):
                        for k in [k2 for k2, v in d.items() if v is dst]:
                            del d[k]
    except Exception:
        pass
    finally:
        drop(conn)
        try:
            conn.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8788)
    ap.add_argument("--secret", default=os.environ.get("RELAY_SECRET", ""))
    args = ap.parse_args()
    global SECRET
    SECRET = args.secret or SECRET
    if not SECRET:
        raise SystemExit("RELAY_SECRET required (env or --secret)")

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", args.port))
    srv.listen(128)
    print(f"[relay] listening on :{args.port}", flush=True)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle, args=(conn, addr),
                         daemon=True).start()


if __name__ == "__main__":
    main()
