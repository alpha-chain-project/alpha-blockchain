#!/usr/bin/env python3
"""alphaweb -- the Alpha Blockchain website + explorer server.

Serves the static site in ./website and a JSON API (/api/*) that proxies
to a running alphad node's JSON-RPC.

Usage:
    python alphad.py --chain regtest --datadir ./data     # node on :18443
    python alphaweb.py --port 8080                        # site on :8080
"""

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from alpha import rpc

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "website")


class RateLimiter:
    """Simple per-key sliding-window rate limiter (in-memory)."""

    def __init__(self):
        self._hits: dict = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < window]
            if len(hits) >= limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            if len(self._hits) > 10000:      # bound memory
                self._hits.clear()
            return True


# public-facing abuse limits (per client IP)
_RL = RateLimiter()
_RL_RULES = {
    "minework": (12, 60),      # 12 templates / min per IP
    "submitwork": (60, 60),    # share batches + block submissions / min per IP
    "poolinfo": (30, 60),      # pool balance queries / min per IP
    "broadcast": (800, 60),    # split large sends need many independent txs
    "support": (10, 3600),     # 10 support tickets / hour per IP
    "faucet": (5, 86400),      # 5 faucet attempts / day per IP
    # scantxoutset-backed reads — expensive, cap per IP
    "address": (20, 60),
    "utxos": (80, 60),
    "balances": (30, 60),
    "locked": (10, 60),
    "search": (30, 60),
    # market-data reads — cheap index lookups, still cap per IP
    "markets": (60, 60),
    "trades": (60, 60),
    "ohlcv": (60, 60),
    "trade": (60, 60),
    "invoice": (60, 60),
    "peers": (30, 60),
    "pos": (60, 60),
    "posbonds": (30, 60),
    # permissionless bond sweeper — consensus forces payout to the bond
    # owner's own script, so exposing it is safe (no signature needed)
    "poswithdraw": (10, 60),
    # delegator reward claim — client sends a payload it signed itself;
    # node funds from pool UTXOs (same trust model as pos_claim.py)
    "posclaimd": (10, 60),
    # light-client pool — heartbeat/challenge endpoints; cheap local
    # state updates, but register is once-per-device so keep it tight
    "lightregister": (10, 60),
    "lightbeat": (60, 60),
    "lightanswer": (30, 60),
    "lightstatus": (30, 60),
}
# catch-all for routes without a specific rule — every /api/* call proxies
# an RPC to the node, so nothing may be unlimited (anti-DoS)
_RL_DEFAULT = (120, 60)

# public testnet faucet — fixed small amount, one claim per address per
# FAUCET_COOLDOWN seconds, persisted so restarts don't reset it
FAUCET_AMOUNT = 10.0
FAUCET_COOLDOWN = 24 * 3600
_FAUCET_FILE = None          # set in main() from --datadir
_FAUCET_LOCK = threading.Lock()
_FAUCET_CLAIMS: dict = {}    # address -> last claim epoch


def _faucet_load():
    global _FAUCET_CLAIMS
    if not _FAUCET_FILE or not os.path.isfile(_FAUCET_FILE):
        return
    try:
        with open(_FAUCET_FILE) as f:
            _FAUCET_CLAIMS = json.load(f)
    except Exception:
        _FAUCET_CLAIMS = {}


def _faucet_save():
    if not _FAUCET_FILE:
        return
    try:
        tmp = _FAUCET_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_FAUCET_CLAIMS, f)
        os.replace(tmp, _FAUCET_FILE)
    except Exception:
        pass


def faucet_claim(api, address: str):
    """Send FAUCET_AMOUNT test coins to `address` (non-mainnet only —
    enforced again inside claimfaucet). Returns result dict."""
    address = (address or "").strip()
    if not address or len(address) > 128:
        raise rpc.RPCError(rpc.RPC_INVALID_ADDRESS_OR_KEY,
                           "missing/invalid address")
    now = time.time()
    with _FAUCET_LOCK:
        last = _FAUCET_CLAIMS.get(address, 0)
        wait = int(FAUCET_COOLDOWN - (now - last))
        if wait > 0:
            raise rpc.RPCError(
                rpc.RPC_INVALID_PARAMS,
                f"already claimed — next claim in {wait // 3600}h "
                f"{(wait % 3600) // 60}m")
        # reserve the slot BEFORE sending so concurrent requests can't
        # double-claim; rolled back below if the send fails
        _FAUCET_CLAIMS[address] = now
        _faucet_save()
    try:
        txid = api.call("claimfaucet", address, FAUCET_AMOUNT)
    except Exception:
        with _FAUCET_LOCK:
            _FAUCET_CLAIMS.pop(address, None)
            _faucet_save()
        raise
    return {"txid": txid, "address": address, "amount": FAUCET_AMOUNT,
            "cooldown_hours": FAUCET_COOLDOWN // 3600}


class API:
    def __init__(self, host: str, rpcport: int, auth: str | None = None):
        self.host = host
        self.rpcport = rpcport
        self.auth = auth

    def call(self, method, *params):
        return rpc.call(self.host, self.rpcport, method, list(params),
                        auth=self.auth)

    # -- endpoints ------------------------------------------------------------
    # Home and the nav chip call this on every refresh. The RPC behind it
    # takes a few seconds, so a fresh copy is served immediately and a
    # stale copy is served while one background refresh runs.
    _stats_cache = {"t": 0.0, "data": None}
    _stats_lock = threading.Lock()
    _stats_busy = False

    def _compute_stats(self):
        info = self.call("getblockchaininfo")
        mem = self.call("getmempoolinfo")
        try:
            hashps = self.call("getnetworkhashps", 120)
        except Exception:
            hashps = 0
        try:
            peers = self.call("getconnectioncount")
        except Exception:
            # A failed call must not publish 0. That 0 was cached and
            # the homepage kept showing it after the peers were back.
            with self._stats_lock:
                prev = self._stats_cache.get("data") or {}
            peers = prev.get("connections", 0)
        try:
            toks = self.call("listtokens")
        except Exception:
            toks = []
        try:
            pos_enabled = bool(self.call("posinfo").get("enabled"))
        except Exception:
            pos_enabled = None
        data = {
            "chain": info["chain"], "height": info["blocks"],
            "bestblockhash": info["bestblockhash"],
            "difficulty": info["difficulty"],
            "supply": info["supply"], "chainwork": info["chainwork"],
            "mediantime": info["mediantime"],
            "mempool": mem["size"], "hashrate": hashps,
            "connections": peers, "tokens": len(toks),
            "pos_enabled": pos_enabled,
        }
        with self._stats_lock:
            self._stats_cache = {"t": time.time(), "data": data}
        return data

    def _kick_stats(self):
        with self._stats_lock:
            if self._stats_busy:
                return
            API._stats_busy = True

        def run():
            try:
                self._compute_stats()
            except Exception:
                pass
            finally:
                with self._stats_lock:
                    API._stats_busy = False

        threading.Thread(target=run, daemon=True).start()

    def _with_live_peers(self, data):
        """Peer count is one cheap RPC. Don't serve a cached 0 from a
        hashrate refresh that sampled the node mid-reconnect."""
        if not data:
            return data
        try:
            live = self.call("getconnectioncount")
        except Exception:
            return data
        try:
            live = int(live)
        except (TypeError, ValueError):
            return data
        if data.get("connections") == live:
            return data
        out = dict(data)
        out["connections"] = live
        with self._stats_lock:
            cur = self._stats_cache.get("data")
            if cur is not None:
                merged = dict(cur)
                merged["connections"] = live
                self._stats_cache["data"] = merged
        return out

    def stats(self):
        now = time.time()
        with self._stats_lock:
            cached = self._stats_cache["data"]
            age = now - self._stats_cache["t"] if cached else 1e9
        if cached is not None and age < 15:
            return self._with_live_peers(cached)
        if cached is not None and age < 7200:
            self._kick_stats()
            return self._with_live_peers(cached)
        try:
            return self._with_live_peers(self._compute_stats())
        except Exception:
            with self._stats_lock:
                c = self._stats_cache
            if c["data"] is not None and time.time() - c["t"] < 7200:
                out = dict(c["data"])
                out["syncing"] = True
                return self._with_live_peers(out)
            raise

    def blocks(self, n: int = 20):
        n = min(int(n), 200)
        tip = self.call("getblockcount")
        out = []
        for h in range(tip, max(0, tip - n), -1):
            bh = self.call("getblockhash", h)
            b = self.call("getblock", bh, 1)
            out.append({
                "height": b["height"], "hash": b["hash"], "time": b["time"],
                "nTx": b["nTx"], "size": b["size"], "nonce": b["nonce"],
                "merkleroot": b["merkleroot"], "difficulty": b["difficulty"],
            })
        return out

    def block(self, ident: str):
        if ident.isdigit():
            ident = self.call("getblockhash", int(ident))
        return self.call("getblock", ident, 2)

    def tx(self, txid: str):
        return self.call("getrawtransaction", txid, True)

    def mempool(self):
        now = time.time()
        cached = getattr(self, "_mempool_cache", None)
        if cached and now - cached["t"] < 2:
            return cached["data"]
        txids = self.call("getrawmempool") or []
        out = {"txids": txids, "info": self.call("getmempoolinfo")}
        spent = None
        try:
            got = self.call("getmempoolspent")
            if isinstance(got, list):
                spent = got
        except Exception:
            spent = None
        if spent is None:
            # Older nodes do not expose getmempoolspent. Resolve spent
            # outpoints here so the wallet does not fetch every mempool
            # tx over HTTP before a send can start.
            spent = []
            for tid in txids:
                try:
                    tx = self.call("getrawtransaction", tid, True)
                except Exception:
                    continue
                for vin in (tx or {}).get("vin") or []:
                    txid = vin.get("txid")
                    if txid is None:
                        continue
                    spent.append(str(txid) + ":" + str(vin.get("vout", 0)))
        out["spent"] = spent
        self._mempool_cache = {"t": now, "data": out}
        return out

    def recenttxs(self, n: int = 20):
        n = min(int(n), 50)
        tip = self.call("getblockcount")
        out = []
        h = tip
        while len(out) < n and h >= 0 and tip - h < 60:
            b = self.call("getblock", self.call("getblockhash", h), 2)
            for t in reversed(b["tx"]):
                out.append({
                    "txid": t["txid"], "height": h, "time": b["time"],
                    "coinbase": "coinbase" in t["vin"][0],
                    "value": sum(v["value"] for v in t["vout"]),
                    "nOut": len(t["vout"]),
                })
            h -= 1
        return out[:n]

    def address(self, addr: str):
        # limit caps the serialized UTXO list (huge miner addresses have
        # 100k+ outputs); "matched" still reports the true count
        scan = self.call("scantxoutset", "start", addr, 2000)
        utxos = scan.get("unspents", [])
        balance = scan.get("total_amount", 0.0) or sum(
            u["amount"] for u in utxos)
        utxo_count = scan.get("matched", len(utxos))
        tokbal = []
        try:
            tokbal = self.call("listtokenbalances", addr)
        except Exception:
            pass
        # full address history from the txindex (instant, complete)
        txs = []
        try:
            hist = self.call("addresshistory", addr, 800)
            for t in hist.get("transactions", []):
                if t["direction"] > 0:
                    txs.append({"txid": t["txid"], "height": t["height"],
                                "time": t["time"],
                                "amount": t["value"] / 1e8})
                else:
                    txs.append({"txid": t["txid"], "height": t["height"],
                                "time": t["time"], "sent": True})
        except Exception:
            pass
        return {"address": addr, "balance": balance,
                "utxo_count": utxo_count, "utxos": utxos[:200],
                "tokens": tokbal, "transactions": txs}

    def balances(self, addrs_csv: str):
        """One scantxoutset scan → balance+tokens for MANY addresses.
        (per-address /api/address does a full scan EACH — too heavy)."""
        addrs = [a.strip() for a in addrs_csv.split(",") if a.strip()]
        # cap fan-out: every address costs an RPC listtokenbalances call
        addrs = addrs[:100]
        wanted = set(addrs)
        # ask the node to filter server-side — a full 200k+ UTXO scan per
        # call is what made /api/balances take ~14 s
        scan = self.call("scantxoutset", "start", addrs_csv)
        if not isinstance(scan, dict) or scan.get("success") is False:
            raise RuntimeError("balance scan failed")
        out = {a: {"balance": 0.0, "utxo_count": 0, "tokens": []}
               for a in addrs}
        for u in scan.get("unspents", []):
            a = u.get("address")
            if a in wanted:
                out[a]["balance"] += u.get("amount", 0)
                out[a]["utxo_count"] += 1
        for a in addrs:
            try:
                out[a]["tokens"] = self.call("listtokenbalances", a)
            except Exception:
                pass
        return out

    def locked(self, addrs_csv: str):
        """Locked mining coins and per-batch unlock countdown."""
        return self.call("scanlocked", addrs_csv or "")

    def tokens(self):
        return self.call("listtokens")

    def token(self, tid: str):
        info = self.call("gettokeninfo", tid)
        holders = self.call("gettokenholders", tid)
        return {"info": info, "holders": holders}

    def markets(self):
        return self.call("dexmarkets")

    def trades(self, market: str, limit: str):
        return self.call("dextrades", market or "", int(limit))

    def ohlcv(self, market: str, interval: str, limit: str):
        return self.call("dexohlcv", market, interval, int(limit))

    def pos(self):
        """Public PoS finality status: info + validator list + finalized
        checkpoint summary. Read-only — voting/bonding stay on node RPC."""
        info = self.call("posinfo")
        out = {"info": info}
        try:
            out["validators"] = self.call("posvalidators")
        except Exception:
            out["validators"] = []
        try:
            fin = self.call("posfinality")
            out["finalized_count"] = fin.get("count", 0)
        except Exception:
            pass
        return out

    def search(self, q: str):
        q = q.strip()
        if q.isdigit():
            return {"type": "block", "id": q}
        if len(q) == 64:
            try:
                int(q, 16)
                try:
                    self.call("getblockheader", q)
                    return {"type": "block", "id": q}
                except Exception:
                    return {"type": "tx", "id": q}
            except ValueError:
                pass
        return {"type": "address", "id": q}


def _normalize_api_path(path: str) -> str:
    """/api/v1/... is the same surface as /api/...

    v1 is frozen: a breaking change ships as /api/v2 and leaves /api/
    and /api/v1/ on this behavior until a documented cutover.
    """
    if path == "/api/v1":
        return "/api/"
    if path.startswith("/api/v1/"):
        return "/api/" + path[len("/api/v1/"):]
    return path


def make_handler(api: API):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = urlparse(self.path).path
            qs = parse_qs(urlparse(self.path).query)
            path = _normalize_api_path(path)
            if path.startswith("/api/"):
                self._api(path, qs)
            else:
                self._static(path)

        def do_POST(self):
            path = _normalize_api_path(urlparse(self.path).path)
            if path.startswith("/api/"):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    self.send_error(400)
                    return
                # bound the body: an unbounded read lets one connection
                # pin a thread (and memory) on the public port
                # 2 MiB: a MAX_TX_WEIGHT transaction is ~400 kB raw,
                # ~800 kB as hex, plus form encoding.
                if n < 0 or n > 2 * 1024 * 1024:
                    self.send_error(413)
                    return
                try:
                    body = self.rfile.read(n).decode("utf-8", "replace")
                except OSError:
                    return
                qs = parse_qs(body)
                payload = {}
                if body.strip().startswith("{"):
                    try:
                        payload = json.loads(body)
                    except json.JSONDecodeError:
                        self.send_error(400)
                        return
                    if isinstance(payload, dict):
                        for key, value in payload.items():
                            qs[str(key)] = [str(value)]
                self._api(path, qs, payload)
            else:
                self.send_error(404)

        def _client_ip(self) -> str:
            # behind nginx: real IP comes in X-Forwarded-For — but only
            # trust it when the direct peer is a local reverse proxy;
            # a remote client could otherwise spoof it to bypass limits
            peer = self.client_address[0]
            xff = self.headers.get("X-Forwarded-For", "")
            if xff and peer in ("127.0.0.1", "::1"):
                return xff.split(",")[0].strip()[:64]
            return peer

        def _api(self, path, qs, body=None):
            route = path[5:].strip("/")
            rule = _RL_RULES.get(route) or \
                _RL_RULES.get(route.split("/", 1)[0]) or _RL_DEFAULT
            ip = self._client_ip()
            limit, window = rule
            # Rate-limit bucket must be the ROUTE CLASS, not the full
            # path: keying on "address/<addr>:ip" gave every queried
            # address its own bucket, so /api/address/* (a full
            # scantxoutset scan each) was effectively unlimited.
            bucket = route if route in _RL_RULES \
                else route.split("/", 1)[0]
            if not _RL.allow(f"{bucket}:{ip}", limit, window):
                self._json({"error": "rate limited — slow down"}, 429)
                return
            try:
                if route == "trade" or route.startswith("trade/"):
                    from market.book import TradeError
                    from market.service import handle as trade_handle
                    try:
                        out = trade_handle(route, qs, body or {})
                    except TradeError as e:
                        self._json({"error": str(e)}, 400)
                        return
                elif route == "stats":
                    out = api.stats()
                elif route == "blocks":
                    out = api.blocks(qs.get("n", ["20"])[0])
                elif route.startswith("block/"):
                    out = api.block(route[6:])
                elif route.startswith("tx/"):
                    out = api.tx(route[3:])
                elif route == "mempool":
                    out = api.mempool()
                elif route == "txs":
                    out = api.recenttxs(qs.get("n", [20])[0])
                elif route.startswith("address/"):
                    out = api.address(route[8:])
                elif route == "tokens":
                    out = api.tokens()
                elif route == "balances":
                    out = api.balances(qs.get("addrs", [""])[0])
                elif route == "locked":
                    out = api.locked(qs.get("addrs", [""])[0])
                elif route.startswith("token/"):
                    out = api.token(route[6:])
                elif route == "markets":
                    out = api.markets()
                elif route == "trades":
                    out = api.trades(qs.get("market", [""])[0],
                                     qs.get("limit", ["100"])[0])
                elif route == "ohlcv":
                    out = api.ohlcv(qs.get("market", [""])[0],
                                    qs.get("interval", ["1h"])[0],
                                    qs.get("limit", ["200"])[0])
                elif route.startswith("invoice/"):
                    # public merchant-invoice status (checkout polling)
                    out = api.call("getinvoice", route[8:])
                elif route == "version":
                    out = {"api": "v1",
                           "alias": "/api/v1/",
                           "policy": "breaking changes ship as /api/v2; "
                                     "/api/ and /api/v1/ stay compatible"}
                elif route == "pos":
                    out = api.pos()
                elif route == "posbonds":
                    a = qs.get("address", [None])[0]
                    out = api.call("posbonds", *([a] if a else []))
                elif route == "poswithdraw":
                    a = qs.get("address", [None])[0]
                    out = api.call("poswithdraw", *([a] if a else []))
                elif route == "posclaimd":
                    p = (body or {}).get("payload") or \
                        qs.get("payload", [""])[0]
                    out = api.call("posclaimd", p)
                elif route == "peers":
                    # node dashboard: peers + bans + mempool + chain
                    out = {
                        "peers": api.call("getpeerinfo"),
                        "banned": api.call("getbanlist"),
                        "connections": api.call("getconnectioncount"),
                        "mempool": api.call("getmempoolinfo"),
                        "info": api.call("getblockchaininfo"),
                    }
                elif route == "search":
                    out = api.search(qs.get("q", [""])[0])
                elif route == "minework":
                    addr = qs.get("address", [""])[0]
                    pool = qs.get("pool", ["0"])[0] in ("1", "true", "yes")
                    if pool:
                        try:
                            out = api.call("getwork", addr, True)
                        except Exception as exc:
                            # Node has no pool yet. Return solo work and say
                            # so — do not pretend pool shares are being credited.
                            out = api.call("getwork", addr)
                            if isinstance(out, dict):
                                out["pool"] = False
                                out["pool_error"] = str(exc)
                    else:
                        out = api.call("getwork", addr)
                elif route == "submitwork":
                    wid = qs.get("workid", [""])[0]
                    if "nonces" in qs:      # batched share submission
                        try:
                            nonces = [int(x) for x in
                                      qs["nonces"][0].split(",") if x.strip()]
                        except ValueError:
                            nonces = []
                        if len(nonces) > 500:
                            nonces = nonces[:500]
                    else:
                        nonces = int(qs.get("nonce", ["0"])[0])
                    try:
                        out = api.call("submitwork", wid, nonces)
                    except Exception:
                        # old node: only single-int submissions understood
                        if isinstance(nonces, list):
                            out = {"shares_accepted": 0,
                                   "shares_rejected": len(nonces)}
                        else:
                            raise
                elif route == "poolinfo":
                    try:
                        out = api.call("poolinfo",
                                       qs.get("address", [None])[0])
                    except Exception:
                        out = {"pending_alpha": 0, "pending_sats": 0,
                               "pool": "offline"}
                elif route.startswith("utxos/"):
                    # unspent outputs for one address (for the web wallet)
                    addr = route[6:]
                    scan = api.call("scantxoutset", "start", addr)
                    tip = api.call("getblockcount")
                    out = {"address": addr, "height": tip,
                           "utxos": scan.get("unspents", [])}
                elif route == "broadcast":
                    out = api.call("sendrawtransaction",
                                   qs.get("hex", [""])[0])
                elif route == "support":
                    name = qs.get("name", [""])[0][:80]
                    contact = qs.get("contact", [""])[0][:120]
                    topic = qs.get("topic", ["general"])[0][:40]
                    msg = qs.get("message", [""])[0][:4000]
                    if not msg.strip():
                        out = {"error": "message required"}
                    else:
                        dbp = os.environ.get(
                            "SUPPORT_DB",
                            os.path.expanduser("~/alpha-data/support.db"))
                        os.makedirs(os.path.dirname(dbp), exist_ok=True)
                        c = sqlite3.connect(dbp)
                        c.execute("""CREATE TABLE IF NOT EXISTS tickets(
                            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT,
                            contact TEXT, topic TEXT, message TEXT,
                            status TEXT DEFAULT 'open', ts TEXT)""")
                        c.execute("INSERT INTO tickets(name,contact,topic,"
                                  "message,ts) VALUES(?,?,?,?,"
                                  "datetime('now'))",
                                  (name, contact, topic, msg))
                        c.commit(); c.close()
                        # notify admin via bot if configured
                        tok = os.environ.get("TG_BOT_TOKEN", "")
                        chat = os.environ.get("SUPPORT_CHAT_ID", "")
                        if tok and chat:
                            try:
                                body = json.dumps({
                                    "chat_id": chat,
                                    "text": f"🎫 Support ticket\n"
                                            f"From: {name} ({contact})\n"
                                            f"Topic: {topic}\n\n{msg}"}).encode()
                                urllib.request.urlopen(
                                    f"https://api.telegram.org/bot{tok}"
                                    "/sendMessage", data=body, timeout=15)
                            except Exception:
                                pass
                        out = {"ok": True, "message": "ticket submitted"}
                elif route == "dexorders":
                    out = api.call("dexorders")
                # ---- public read-only protocol APIs ----
                elif route == "pools":
                    out = api.call("ammpools")
                elif route == "nfts":
                    out = api.call("listnfts")
                elif route == "nftorders":
                    out = api.call("nftorders")
                elif route == "domains":
                    out = api.call("listdomains")
                elif route.startswith("domain/"):
                    out = api.call("resolvedomain", route[7:])
                elif route.startswith("identity/"):
                    out = api.call("resolveidentity", route[9:])
                elif route.startswith("kyc/"):
                    out = api.call("kycstatus", route[4:])
                elif route == "feeds":
                    out = api.call("oraclefeeds")
                elif route.startswith("feedhist/"):
                    out = api.call("oraclehistory", route[9:])
                elif route.startswith("feed/"):
                    out = api.call("oraclelatest", route[5:])
                elif route == "agents":
                    out = api.call("listagents")
                elif route == "receipts":
                    out = api.call("paymentreceipts")
                elif route == "loans":
                    out = api.call("listloans")
                elif route == "escrows":
                    out = api.call("listescrows")
                elif route == "invoices":
                    out = api.call("listinvoices")
                elif route == "items":
                    out = api.call("listitems")
                elif route.startswith("item/"):
                    out = api.call("itemhistory", route[5:])
                elif route == "certs":
                    out = api.call("listcertificates")
                elif route.startswith("cert/"):
                    out = api.call("verifycertificate", route[5:])
                elif route == "businesses":
                    out = api.call("listbusinesses")
                elif route.startswith("business/"):
                    out = api.call("businessinfo", route[9:])
                elif route == "retirements":
                    out = api.call("retirementcerts")
                elif route == "games":
                    out = api.call("gamerecords", qs.get("game", [None])[0])
                elif route == "stakes":
                    out = api.call("liststakes")
                elif route == "stakeinfo":
                    out = api.call("stakeinfo")
                elif route == "faucet":
                    out = faucet_claim(api, qs.get("address", [""])[0])
                elif route.startswith("light"):
                    out = _light_route(api, route, qs, body or {})
                else:
                    self._json({"error": "not found"}, 404)
                    return
                self._json(out)
            except rpc.RPCError as e:
                self._json({"error": str(e)}, 404)
            except Exception as e:  # noqa: BLE001
                self._json({"error": str(e)}, 500)

        def _static(self, path):
            if path in ("/", ""):
                path = "/index.html"
            web_root = os.path.normpath(WEB_DIR)
            target = os.path.normpath(os.path.join(web_root, path.lstrip("/")))
            try:
                inside = os.path.commonpath([web_root, target]) == web_root
            except ValueError:
                inside = False
            if not inside:
                self.send_error(403)
                return
            if not os.path.isfile(target):
                self.send_error(404)
                return
            ctype = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css",
                ".js": "application/javascript",
                ".svg": "image/svg+xml",
                ".png": "image/png",
                ".json": "application/json",
                ".ico": "image/x-icon",
                ".woff2": "font/woff2",
                ".txt": "text/plain; charset=utf-8",
                ".xml": "application/xml",
                ".webmanifest": "application/manifest+json",
                ".md": "text/markdown; charset=utf-8",
            }.get(os.path.splitext(target)[1], "application/octet-stream")
            with open(target, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            if ctype.startswith("text/html"):
                self.send_header("Cache-Control", "no-cache, must-revalidate")
            else:
                self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), interest-cohort=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' https://bsc-dataseed.binance.org https://bsc-dataseed1.defibit.io https://bsc.publicnode.com; font-src 'self'; worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj, status=200):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), interest-cohort=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


def _light_route(api, route: str, qs: dict, body: dict) -> dict:
    """Light-client pool endpoints — see alpha/lightpool.py."""
    from alpha import constants, lightpool

    def _params_ok(addr: str) -> bool:
        from alpha import script as _script
        for p in constants.NETWORKS.values():
            try:
                _script.script_for_address(addr, p)
                return True
            except Exception:
                continue
        return False

    # lightpool._valid_address uses one params set; wrap to accept any
    # network's address encoding (alpha1 bech32 is network-agnostic).
    if route == "lightregister":
        did = (body.get("device_id") or qs.get("device_id", [""])[0]).strip()
        addr = (body.get("address") or qs.get("address", [""])[0]).strip()
        if not _params_ok(addr):
            return {"error": "invalid payout address"}
        # bypass lightpool's single-params check by validating here
        orig = lightpool._valid_address
        lightpool._valid_address = lambda a, p: _params_ok(a)
        try:
            return lightpool.register(did, addr, None)
        finally:
            lightpool._valid_address = orig
    if route == "lightbeat":
        did = (body.get("device_id") or qs.get("device_id", [""])[0]).strip()

        def block_hash_at(h: int):
            return api.call("getblockhash", h)

        try:
            tip = api.call("getblockcount")
        except Exception:
            tip = 0
        return lightpool.heartbeat(did, None, tip, block_hash_at)
    if route == "lightanswer":
        did = (body.get("device_id") or qs.get("device_id", [""])[0]).strip()
        cid = (body.get("challenge_id")
               or qs.get("challenge_id", [""])[0]).strip()
        bh = (body.get("hash") or qs.get("hash", [""])[0]).strip()
        return lightpool.answer(did, cid, bh)
    if route == "lightstatus":
        did = (body.get("device_id") or qs.get("device_id", [""])[0]).strip()
        return lightpool.status(did, None)
    return {"error": "not found"}


def main():
    p = argparse.ArgumentParser(prog="alphaweb")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--rpcport", type=int, default=18443,
                   help="alphad RPC port")
    p.add_argument("--rpchost", default="127.0.0.1")
    p.add_argument("--datadir", default="./data-regtest",
                   help="node datadir for .cookie auth")
    args = p.parse_args()

    global _FAUCET_FILE
    _FAUCET_FILE = os.path.join(args.datadir, "faucet_state.json")
    _faucet_load()

    api = API(args.rpchost, args.rpcport, rpc.get_cookie(args.datadir)
              or rpc.get_cookie("./demo-data"))
    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(api))
    httpd.daemon_threads = True
    print(f"Alpha Web running at http://{args.host}:{args.port} "
          f"(node rpc {args.rpchost}:{args.rpcport})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
