"""Daily light-client pool payout.

Splits the pool wallet's spendable balance equally among devices that
were eligible today (uptime >= 80%, challenge pass >= 80% — see
alpha/lightpool.py). One batch transaction pays every eligible address;
the network fee comes out of the pool.

Usage:
    python alpha/poolpayout.py [--api http://127.0.0.1:8080/api] [--dry-run]

Cron example (daily, after UTC midnight + a few minutes):
    5 0 * * * cd /path/to/blockchain && python alpha/poolpayout.py \
        >> pool-data/payout.log 2>&1
"""

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import (bip32, constants, crypto, lightpool, script,
                   transaction, utils, wallet as _wallet)

POOL_WALLET = os.path.join("pool-data", "wallet.json")
MIN_PAYOUT_SATS = 1000          # ignore dust shares
FEE_PER_INPUT = 60              # conservative vbyte estimate * 1 sat/vB


def _api(base: str, path: str):
    with urllib.request.urlopen(base.rstrip("/") + "/" + path, timeout=30) as r:
        return json.loads(r.read())


def _post(base: str, path: str, form: dict):
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(base.rstrip("/") + "/" + path, data=data)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def pool_key(params):
    """Return (priv, pub, pkh, address) for the pool's BIP84 segwit key."""
    w = _wallet.Wallet(params, POOL_WALLET)
    if not w.hd_seed:
        raise SystemExit("pool wallet has no HD seed — run setup first")
    node = bip32.HDKey.from_seed(w.hd_seed).derive("m/84'/0'/0'/0/0")
    key = _wallet.WalletKey(node.priv, True)
    addr = key.address(_wallet.ADDRTYPE_BECH32, params)
    return node.priv, key.pubkey, key.pubkey_hash, addr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8080/api")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wallet", default=POOL_WALLET)
    args = ap.parse_args()

    global POOL_WALLET
    POOL_WALLET = args.wallet

    params = constants.MAINNET
    priv, pub, pkh, addr = pool_key(params)
    print(f"pool address: {addr}")

    devices = lightpool.eligible_devices()
    if not devices:
        print("no eligible devices today — nothing to pay")
        return 0
    info = _api(args.api, "address/" + urllib.parse.quote(addr))
    tip_h = int(_api(args.api, "stats").get("height", 0))
    if tip_h < lightpool.REWARDS_START_HEIGHT:
        print(f"chain height {tip_h} below rewards start "
              f"{lightpool.REWARDS_START_HEIGHT} — nothing to pay")
        return 0
    print(f"eligible devices: {len(devices)}")

    utxos = info.get("utxos") or []
    tip = tip_h
    # conservative: only spend outputs at least COINBASE_MATURITY deep —
    # covers both coinbase and regular outputs safely
    mature = [u for u in utxos
              if tip - u.get("height", 0) >= params.coinbase_maturity]
    total = sum(int(round(u["amount"] * 1e8)) for u in mature)
    if not mature or total <= 0:
        print("pool has no spendable UTXOs")
        return 1
    print(f"pool balance: {total / 1e8:.4f} ALPHA "
          f"({len(mature)} utxos, tip {tip})")

    n = len(devices)
    fee = FEE_PER_INPUT * len(mature) + 34 * n + 10
    share = (total - fee) // n
    if share < MIN_PAYOUT_SATS:
        print(f"share {share} sats below dust — pool too small "
              f"({total} sats, {n} devices)")
        return 1

    # dedupe payout addresses — two devices may share one wallet
    payouts: dict[str, int] = {}
    for d in devices:
        payouts[d["address"]] = payouts.get(d["address"], 0) + share
    payouts = {a: v for a, v in payouts.items() if v >= MIN_PAYOUT_SATS}
    if not payouts:
        print("all shares below dust after dedupe")
        return 1

    outs = [transaction.TxOut(v, script.script_for_address(a, params))
            for a, v in payouts.items()]
    change = total - sum(v for _, v in payouts.items()) - fee
    pool_spk = script.script_p2wpkh(pkh)
    if change >= MIN_PAYOUT_SATS:
        outs.append(transaction.TxOut(change, pool_spk))
    else:
        # fold dust change into the fee
        fee += change

    tx = transaction.Transaction(
        version=2,
        vin=[transaction.TxIn(transaction.OutPoint(
            bytes.fromhex(u["txid"])[::-1], u["vout"])) for u in mature],
        vout=outs,
        locktime=0,
    )
    script_code = script.script_p2pkh(pkh)
    for i, u in enumerate(mature):
        value = int(round(u["amount"] * 1e8))
        sighash = tx.signature_hash_v0(
            script_code, i, value, transaction.SIGHASH_ALL)
        sig = crypto.ecdsa_sign_der(sighash, priv) + b"\x01"
        tx.vin[i].script_sig = b""
        tx.vin[i].witness = [sig, pub]

    raw = tx.serialize().hex()
    txid = tx.txid_hex()
    print(f"payout tx: {txid}  outputs={len(outs)}  fee≈{fee} sats")
    for a, v in list(payouts.items())[:5]:
        print(f"  -> {a}  {v / 1e8:.8f} ALPHA")
    if len(payouts) > 5:
        print(f"  ... and {len(payouts) - 5} more")

    if args.dry_run:
        print("dry-run — not broadcasting")
        return 0
    res = _post(args.api, "broadcast", {"hex": raw})
    if isinstance(res, dict) and res.get("error"):
        print("broadcast error:", res["error"])
        return 1
    print("broadcast:", res.get("result", res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
