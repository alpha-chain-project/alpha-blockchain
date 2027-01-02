"""Stratum mining protocol server — the interface real miners/ASICs use.

Two modes per connection (chosen at mining.authorize):

  solo  — username is the ALPHA payout address. The node serves block
          templates as mining.notify jobs; a submitted nonce that meets
          the block target is submitted as a full block paying 100% of
          the reward to that address.

  pool  — username is "<address>@pool". The coinbase pays the pool
          payout address; nonces meeting the (vardiff-adjusted) share
          target are credited pro-rata via node.pool, and a block win
          distributes the reward automatically. vardiff targets ~1
          share / 5 s per session and is pushed via mining.set_difficulty.

Wire format: newline-delimited JSON over TCP.
  mining.subscribe / mining.extranonce.subscribe / mining.authorize /
  mining.notify (server->client) / mining.submit / mining.set_difficulty
"""

import hashlib  # noqa: F401  (kept for future digest helpers)
import hmac
import json
import os
import secrets as _secrets
import socket
import threading
import time

from . import constants, miner, script
from .block import Block, BlockHeader, merkle_root
from .transaction import Transaction
from .utils import (BytesReader, compact_to_target, hash_to_hex, now,
                    ser_compact_size)

STRATUM_PORT = 8335

# vardiff tuning: aim ~1 share per VARDIFF_TARGET_SECS per session;
# adjust at most x4 per VARDIFF_INTERVAL, share mult bounded [1, 2^40]
VARDIFF_INTERVAL = 30.0
VARDIFF_TARGET_SECS = 5.0
SHARE_MULT_MAX = 1 << 40
SHARE_TARGET_CAP = 1 << 255     # never exceed 2^255 (matches pool cap)
DIFF1_TARGET = 1 << 224         # stratum difficulty-1 reference


def _pow_dsha(b: bytes, version: int) -> bytes:
    """PoW digest matching block.pow_digest (v1 sha256d / v2 +SHA3-256)."""
    from .block import pow_digest
    return pow_digest(b, version)


def _load_secret(data_dir: str | None) -> str:
    """Return the stratum authorization secret.

    Priority: ALPHA_STRATUM_SECRET env var > <datadir>/stratum.secret
    (auto-generated on first use, mode 0600). Stratum refuses to authorize
    without it — this keeps public stratum ports from being farmed by
    anonymous ASICs.
    """
    env = os.environ.get("ALPHA_STRATUM_SECRET", "").strip()
    if env:
        return env
    path = os.path.join(data_dir or ".", "stratum.secret")
    try:
        with open(path) as f:
            s = f.read().strip()
            if s:
                return s
    except OSError:
        pass
    s = _secrets.token_hex(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(s + "\n")
    except OSError:
        pass
    return s


def _display(b: bytes) -> str:
    return hash_to_hex(b)


def _merkle_branch(txids: list) -> list:
    """Sibling-hash path for tx index 0 (coinbase) up to the merkle root."""
    level = list(txids)
    branch = []
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        branch.append(_display(level[1]))
        level = [merkle_root([level[i], level[i + 1]])
                 for i in range(0, len(level), 2)]
    return branch


class StratumSession:
    # abuse limits (solo mining: a valid share IS a block — legit submits
    # are rare, so tight limits cost honest miners nothing)
    MAX_SUBMITS_PER_MIN = 60
    AUTH_TIMEOUT = 300          # seconds to authorize before we drop

    def __init__(self, conn, addr, node, secret: str = ""):
        self.conn = conn
        self.addr = addr
        self.node = node
        self.secret = secret
        self.sid = None                # extranonce1 (4 bytes)
        self.payout_spk = None
        self.pool_mode = False         # "<addr>@pool" at authorize
        self.credit_addr = None        # miner address for share credit
        self.share_mult = 1_000_000    # share_target = block_target * mult
        self.share_target = 0
        self.cur_block_target = 0
        self._vd_last = time.time()
        self._vd_count = 0
        self.jobs = {}                 # job_id -> job dict
        self.job_seq = 0
        self.buf = b""
        self.alive = True
        self._submit_hits = []
        self._t0 = time.time()

    # -- helpers ---------------------------------------------------------
    def send(self, obj):
        try:
            self.conn.sendall((json.dumps(obj) + "\n").encode())
        except OSError:
            self.alive = False

    def reply(self, mid, result):
        self.send({"id": mid, "result": result, "error": None})

    def err(self, mid, code, msg):
        self.send({"id": mid, "result": None,
                   "error": {"code": code, "message": msg}})

    # -- job construction -------------------------------------------------
    def _build_job(self):
        """Create a template for this session's payout address."""
        tip = self.node.chain.tip
        height = tip.height + 1
        eno1 = int.from_bytes(self.sid, "big")
        # extranonce slot: extra_data = eno1(4B) || zeros(4B); slot sits
        # immediately after the extranonce1 bytes inside the scriptSig push.
        extra = eno1.to_bytes(4, "big") + b"\x00" * 4
        need_w = any(e.tx.has_witness()
                     for e in self.node.mempool.txs.values())
        reserved = _secrets.token_bytes(32) if need_w else None
        # pool mode: coinbase pays the pool payout address; the miner's
        # own address is only used for share credit
        if self.pool_mode:
            tp = script.script_for_address(
                self.node.pool.payout_address(), self.node.params)
        else:
            tp = self.payout_spk
        blk = self.node.get_block_template(tp,
                                           extra_data=b"/S/" + extra,
                                           reserved=reserved)
        # fees = coinbase total - subsidy (vout[0] no longer carries the
        # full reward once pool shares are carved out)
        subsidy = self.node.chain.subsidy(height)
        fees = blk.txs[0].total_output_value() - subsidy
        txs = blk.txs[1:]
        cb = blk.txs[0]
        cb_bytes = cb.serialize(include_witness=True)
        # locate the 4-byte extranonce2 slot right after extranonce1
        pos = cb_bytes.find(self.sid)
        if pos < 0:
            raise RuntimeError("extranonce slot not found")
        slot = pos + 4
        coinb1, coinb2 = cb_bytes[:slot].hex(), cb_bytes[slot + 4:].hex()
        txids = [tx.txid() for tx in txs]
        self.job_seq += 1
        jid = f"{self.job_seq:08x}"
        self.jobs[jid] = {
            "coinb1": coinb1, "coinb2": coinb2,
            "txs": txs, "prev": tip.hash, "version": blk.header.version,
            "bits": blk.header.bits, "height": height,
            "txids": txids, "payout_spk": self.payout_spk,
            "height_num": height, "subsidy": subsidy, "fees": fees,
            "reward_sats": blk.txs[0].total_output_value(),
            "block_target": compact_to_target(blk.header.bits),
            "credit_addr": self.credit_addr,
            "reserved": reserved, "need_witness": need_w,
            "ts": max(now(), tip.median_time_past() + 1),
        }
        self.cur_block_target = compact_to_target(blk.header.bits)
        if self.pool_mode:
            self.share_target = min(
                self.cur_block_target * self.share_mult,
                SHARE_TARGET_CAP)
            self._push_diff()
        if len(self.jobs) > 16:
            self.jobs.pop(next(iter(self.jobs)))
        branch = _merkle_branch([cb.txid()] + txids)
        self.send([None, jid, _display(tip.hash), coinb1, coinb2, branch,
                   "%08x" % blk.header.version, "%08x" % blk.header.bits,
                   "%08x" % self.jobs[jid]["ts"], True])
        return jid

    # -- vardiff -------------------------------------------------------------
    def _push_diff(self):
        """Advertise the current share target as a stratum difficulty."""
        if not self.share_target:
            return
        diff = DIFF1_TARGET / self.share_target
        self.send({"id": None, "method": "mining.set_difficulty",
                   "params": [diff]})

    def _vardiff(self):
        """Adjust share_mult toward ~1 share / VARDIFF_TARGET_SECS."""
        now_t = time.time()
        elapsed = max(1.0, now_t - self._vd_last)
        shares = self._vd_count
        self._vd_last, self._vd_count = now_t, 0
        rate = shares / elapsed
        target_rate = 1.0 / VARDIFF_TARGET_SECS
        if rate <= 0:
            new_mult = self.share_mult * 4        # too quiet -> easier
        else:
            new_mult = int(self.share_mult * target_rate / rate)
        # clamp step to x4 either direction per interval
        new_mult = max(1, min(new_mult, SHARE_MULT_MAX))
        new_mult = max(max(1, self.share_mult // 4),
                       min(new_mult, self.share_mult * 4))
        if new_mult == self.share_mult:
            return
        self.share_mult = new_mult
        if self.cur_block_target:
            self.share_target = min(
                self.cur_block_target * self.share_mult,
                SHARE_TARGET_CAP)
            self._push_diff()

    # -- submit -----------------------------------------------------------
    def _submit(self, params):
        # rate limit: spammed submits cost a merkle+PoW check each
        now_t = time.time()
        self._submit_hits = [t for t in self._submit_hits
                             if now_t - t < 60]
        if len(self._submit_hits) >= self.MAX_SUBMITS_PER_MIN:
            self.err(None, 23, "submit rate limit exceeded")
            return
        self._submit_hits.append(now_t)
        try:
            _worker, jid, eno2h, ntimeh, nonceh = params[:5]
        except Exception:
            self.err(None, 20, "invalid params")
            return
        job = self.jobs.get(jid)
        if job is None:
            self.err(None, 21, "unknown job")
            return
        try:
            eno2 = bytes.fromhex(eno2h)
            if len(eno2) != 4:
                raise ValueError("extranonce2 must be 4 bytes")
            cb_bytes = bytes.fromhex(job["coinb1"]) + eno2 + \
                bytes.fromhex(job["coinb2"])
            cb = Transaction.deserialize(cb_bytes)
            root = merkle_root([cb.txid()] + job["txids"])
            hdr = BlockHeader(
                version=job["version"], prev_hash=job["prev"], merkle=root,
                timestamp=int(ntimeh, 16), bits=job["bits"],
                nonce=int(nonceh, 16))
            digest = int.from_bytes(
                _pow_dsha(hdr.serialize(), job["version"]), "little")
            stale = job["prev"] != self.node.chain.tip.hash
            if digest <= job["block_target"]:
                # full block solution
                block = Block(hdr, [cb] + job["txs"])
                self.node.submit_block(block)
                # pool mode: pay shares only if this block became the tip
                if self.pool_mode \
                        and self.node.chain.tip.hash == block.hash():
                    self.node.pool.on_block(self.node.chain.height,
                                            job["reward_sats"])
                self.send({"id": None, "result": True, "error": None})
                return
            if self.pool_mode and not stale \
                    and digest <= self.share_target:
                self.node.pool.add_share(job["credit_addr"])
                self._vd_count += 1
                self.send({"id": None, "result": True, "error": None})
                return
            self.send({"id": None, "result": False, "error": None})
        except Exception as e:
            self.send({"id": None, "result": False,
                       "error": {"code": 22, "message": str(e)[:120]}})

    # -- main loop ----------------------------------------------------------
    def run(self):
        tip_h, mem_n = self.node.chain.height, len(self.node.mempool.txs)
        while self.alive:
            # drop connections that never authorize (port scanners etc.)
            if self.payout_spk is None \
                    and time.time() - self._t0 > self.AUTH_TIMEOUT:
                break
            try:
                self.conn.settimeout(0.5)
                data = self.conn.recv(65536)
                if not data:
                    break
                self.buf += data
                # memory-DoS guard: a client that never sends '\n' must not
                # grow the buffer without bound
                if len(self.buf) > 1024 * 1024:
                    break
                while b"\n" in self.buf:
                    line, self.buf = self.buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        req = json.loads(line)
                    except Exception:
                        continue
                    self._handle(req)
            except socket.timeout:
                pass
            except OSError:
                break
            # push fresh work when tip or mempool changed
            h, m = self.node.chain.height, len(self.node.mempool.txs)
            if self.payout_spk and (h != tip_h or m != mem_n):
                tip_h, mem_n = h, m
                self._build_job()
            # vardiff: periodically retune the share target (pool mode)
            if self.pool_mode and self.payout_spk \
                    and time.time() - self._vd_last >= VARDIFF_INTERVAL:
                self._vardiff()

    def _handle(self, req):
        mid, method, params = req.get("id"), req.get("method"), \
            req.get("params") or []
        if method == "mining.subscribe":
            self.sid = __import__("secrets").token_bytes(4)
            self.reply(mid, [None, self.sid.hex(), 4, 4])
        elif method in ("mining.extranonce.subscribe",):
            self.reply(mid, True)
        elif method == "mining.authorize":
            user = params[0] if params else ""
            password = params[1] if len(params) > 1 else ""
            # "<address>@pool" opts into pool-share mode; bare address = solo
            pool_mode = False
            if "@" in user:
                user, suf = user.rsplit("@", 1)
                pool_mode = (suf == "pool")
            # constant-time secret check — without it anyone could attach
            # ASICs to a public stratum port and take all the blocks
            if not self.secret or not hmac.compare_digest(
                    str(password), self.secret):
                self.reply(mid, False)
                return
            try:
                spk = script.script_for_address(user, self.node.params)
            except Exception:
                self.reply(mid, False)
                return
            first = self.payout_spk is None
            self.payout_spk = spk
            self.pool_mode = pool_mode
            self.credit_addr = user
            if pool_mode:
                self.share_target = min(
                    self.cur_block_target * self.share_mult,
                    SHARE_TARGET_CAP) if self.cur_block_target else 0
            self.reply(mid, True)
            # build a job only on the first authorize — re-authorize must
            # not let a client force template rebuilds (CPU DoS)
            if first:
                try:
                    self._build_job()
                except Exception as e:
                    self.err(mid, 23, f"job build failed: {e}")
        elif method == "mining.submit":
            self._submit(params)
        elif method == "mining.get_transactions":
            self.reply(mid, [])          # segwit-tx serving not used
        else:
            self.err(mid, 1, "unsupported method")


MAX_SESSIONS = 256        # cap concurrent miners (thread-exhaustion guard)


def serve(node, port: int = STRATUM_PORT):
    """Start the stratum TCP server (call from a thread)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(64)
    sessions = []
    secret = _load_secret(getattr(node, "data_dir", None))
    print(f"stratum auth: secret required "
          f"({'env ALPHA_STRATUM_SECRET' if os.environ.get('ALPHA_STRATUM_SECRET') else 'file stratum.secret in datadir'})")

    def accept_loop():
        while not node.stopped:
            try:
                conn, addr = srv.accept()
            except OSError:
                break
            sessions[:] = [s for s in sessions if s.alive]
            if len(sessions) >= MAX_SESSIONS:
                try:
                    conn.close()
                except OSError:
                    pass
                continue
            sess = StratumSession(conn, addr, node, secret)
            sessions.append(sess)
            threading.Thread(target=sess.run, daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()
    print(f"stratum mining server listening on :{port}")
