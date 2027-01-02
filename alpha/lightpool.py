"""Light-client reward pool — device registry, heartbeat, challenges.

Mobile light clients prove they are online and reading the chain by
sending periodic heartbeats; the server occasionally issues a challenge
("what is the hash of block H?") that the client must answer from chain
data it fetched itself. Daily payout splits the pool equally among
eligible devices (uptime >= UP_TIME_MIN and challenge pass rate >=
CHALLENGE_PASS_MIN). State persists to pool-data/lightnodes.json.

This module is imported by alphaweb.py; it never sees private keys.
"""

import json
import os
import secrets
import threading
import time

_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "pool-data"))
_FILE = os.path.join(_DIR, "lightnodes.json")

BEAT_INTERVAL = 300          # expected heartbeat cadence (5 min)
CHALLENGE_EVERY = 6 * 3600    # issue a challenge after this much activity
CHALLENGE_TTL = 3600          # answer window
UPTIME_MIN = 0.85            # fraction of expected beats observed
REWARDS_START_HEIGHT = 218300  # first block paying the light pool
                                # (== light_pool_activation_height; bumped
                                # past deploy tip so all miners upgrade
                                # before the rule activates)
CHALLENGE_PASS_MIN = 0.80    # fraction of issued challenges answered right
MAX_DEVICES = 100_000
MAX_BEATS_PER_DAY = 400      # sanity cap — more beats don't count extra

_lock = threading.Lock()
_state = {"devices": {}}
_loaded = False


def _load():
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        os.makedirs(_DIR, exist_ok=True)
        with open(_FILE) as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("devices"), dict):
            _state["devices"] = data["devices"]
    except Exception:
        pass


def _save():
    try:
        os.makedirs(_DIR, exist_ok=True)
        tmp = _FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_state, f)
        os.replace(tmp, _FILE)
    except Exception:
        pass


def _day(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))


def _dev(device_id: str) -> dict | None:
    return _state["devices"].get(device_id)


def _touch_epoch(d: dict, now: float):
    """Roll the per-day counters when the UTC day changes."""
    today = _day(now)
    ep = d.get("epoch")
    if not isinstance(ep, dict) or ep.get("day") != today:
        d["epoch"] = {
            "day": today,
            "first": now,
            "beats": 0,
            "challenges": 0,
            "passed": 0,
        }
        ep = d["epoch"]
    return ep


def _valid_address(addr: str, params) -> bool:
    try:
        from alpha import script as _script
        _script.script_for_address(addr.strip(), params)
        return True
    except Exception:
        return False


def register(device_id: str, address: str, params) -> dict:
    """Register (or re-register) a light client. device_id is an opaque
    client-generated id; address is the ALPHA payout address."""
    device_id = (device_id or "").strip()
    address = (address or "").strip()
    if not (8 <= len(device_id) <= 128):
        return {"error": "bad device_id"}
    if not _valid_address(address, params):
        return {"error": "invalid payout address"}
    with _lock:
        _load()
        d = _state["devices"].get(device_id)
        now = time.time()
        if d is None:
            if len(_state["devices"]) >= MAX_DEVICES:
                return {"error": "registry full"}
            d = {
                "address": address,
                "created": now,
                "last_beat": 0.0,
                "total_beats": 0,
                "challenges": {},          # cid -> {height, hash, issued, answered, ok}
                "epoch": None,
            }
            _state["devices"][device_id] = d
        else:
            d["address"] = address       # allow payout-address rotation
        _save()
    return {"ok": True, "device_id": device_id}


def heartbeat(device_id: str, params, tip_height: int,
              block_hash_at) -> dict:
    """Record a heartbeat. Returns any pending challenge for the client
    to answer, and issues a new one when due.

    `block_hash_at(height)` must return the consensus block hash hex for
    a recent height (used to mint challenges the client must echo back).
    """
    with _lock:
        _load()
        d = _dev(device_id)
        if d is None:
            return {"error": "unknown device — register first"}
        now = time.time()
        ep = _touch_epoch(d, now)
        # count at most one beat per interval — floods don't inflate uptime
        if now - d.get("last_beat", 0) >= BEAT_INTERVAL * 0.5:
            ep["beats"] = min(ep["beats"] + 1, MAX_BEATS_PER_DAY)
            d["total_beats"] = d.get("total_beats", 0) + 1
        d["last_beat"] = now

        # expire stale challenges, then maybe issue a new one
        challenges = d["challenges"]
        for cid in [c for c, v in challenges.items()
                    if now - v["issued"] > CHALLENGE_TTL]:
            challenges.pop(cid, None)
        pending = next((c for c in challenges.values()
                        if not c["answered"]), None)
        if pending is None:
            active_s = now - ep["first"]
            issued = sum(1 for c in challenges.values()) + ep["challenges"]
            # issue roughly one challenge per CHALLENGE_EVERY of activity
            last_issue = max(
                (c["issued"] for c in challenges.values()), default=ep["first"])
            if active_s >= CHALLENGE_EVERY and \
                    now - last_issue >= CHALLENGE_EVERY * 0.5 and tip_height > 10:
                h = max(1, tip_height - secrets.randbelow(50) - 1)
                try:
                    bh = block_hash_at(h)
                except Exception:
                    bh = None
                if bh:
                    cid = secrets.token_hex(8)
                    challenges[cid] = {
                        "height": h, "hash": bh, "issued": now,
                        "answered": False, "ok": False,
                    }
                    ep["challenges"] += 1
                    d["life_challenges"] = d.get("life_challenges", 0) + 1
                    pending = challenges[cid]
                    _save()
                    return {"ok": True, "challenge": {
                        "id": cid, "height": h}}
        _save()
        out = {"ok": True}
        if pending is not None:
            out["challenge"] = {"id": next(
                k for k, v in challenges.items() if v is pending),
                "height": pending["height"]}
        return out


def answer(device_id: str, challenge_id: str, block_hash: str) -> dict:
    with _lock:
        _load()
        d = _dev(device_id)
        if d is None:
            return {"error": "unknown device"}
        c = d["challenges"].get(challenge_id)
        if c is None:
            return {"error": "unknown challenge"}
        if c["answered"]:
            return {"ok": True, "already": True}
        now = time.time()
        c["answered"] = True
        c["ok"] = (block_hash.strip().lower() == c["hash"].lower()
                   and now - c["issued"] <= CHALLENGE_TTL)
        if c["ok"]:
            _touch_epoch(d, now)["passed"] += 1
            d["life_passed"] = d.get("life_passed", 0) + 1
        _save()
        return {"ok": c["ok"], "correct": c["ok"]}


def status(device_id: str, params) -> dict:
    with _lock:
        _load()
        d = _dev(device_id)
        if d is None:
            return {"error": "unknown device"}
        now = time.time()
        _touch_epoch(d, now)
        life_ch = d.get("life_challenges", 0)
        life_pass = d.get("life_passed", 0)
        uptime = _uptime(d, d["epoch"], now)
        pass_rate = (life_pass / life_ch) if life_ch else 1.0
        # grace period: devices never challenged qualify on uptime alone
        eligible = uptime >= UPTIME_MIN and \
            (life_ch == 0 or pass_rate >= CHALLENGE_PASS_MIN)
        return {
            "ok": True,
            "address": d["address"],
            "last_beat": d.get("last_beat", 0),
            "online": now - d.get("last_beat", 0) < BEAT_INTERVAL * 3,
            "uptime_pct": round(uptime * 100, 1),
            "challenges_total": life_ch,
            "challenges_passed": life_pass,
            "challenge_pass_pct": round(pass_rate * 100, 1),
            "eligible": bool(eligible),
        }


def _uptime(d: dict, ep: dict, now: float) -> float:
    """Fraction of expected beats observed today (capped at 1)."""
    elapsed = max(0.0, now - ep.get("first", now))
    if elapsed < BEAT_INTERVAL * 2:
        return 1.0 if ep.get("beats", 0) > 0 else 0.0
    expected = elapsed / BEAT_INTERVAL
    return min(1.0, ep.get("beats", 0) / expected)


def eligible_devices(now: float | None = None) -> list[dict]:
    """Devices eligible for today's payout: uptime >= 80% and challenge
    pass rate >= 80% (devices with zero issued challenges still qualify
    on uptime alone during the rollout grace period)."""
    now = now or time.time()
    out = []
    with _lock:
        _load()
        for did, d in list(_state["devices"].items()):
            ep = _touch_epoch(d, now)
            up = _uptime(d, ep, now)
            life_ch = d.get("life_challenges", 0)
            life_pass = d.get("life_passed", 0)
            pr = (life_pass / life_ch) if life_ch else 1.0
            # grace: no challenges issued yet -> uptime decides
            ok = up >= UPTIME_MIN and (life_ch == 0 or pr >= CHALLENGE_PASS_MIN)
            if ok:
                out.append({"device_id": did, "address": d["address"],
                            "uptime": up, "challenges": life_ch,
                            "passed": life_pass})
    return out
