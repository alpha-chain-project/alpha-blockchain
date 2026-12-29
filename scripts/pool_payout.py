#!/usr/bin/env python3
"""Trigger matured ALPHA pool payouts through local RPC.

The node wallet must already be unlocked, or the node process must have
ALPHA_POOL_WALLET_PASSPHRASE set. This script never asks for a passphrase.
"""

import argparse
import base64
import json
import os
import sys
import urllib.request


def rpc(datadir, rpcport, method, params=None):
    cookie = open(os.path.join(datadir, ".cookie"), encoding="utf-8").read().strip()
    auth = base64.b64encode(cookie.encode()).decode()
    body = json.dumps({
        "jsonrpc": "1.0", "id": "pool-payout",
        "method": method, "params": params or [],
    }).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{rpcport}/",
        data=body,
        headers={"Authorization": "Basic " + auth,
                 "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.loads(resp.read().decode())
    if out.get("error"):
        raise RuntimeError(out["error"])
    return out["result"]


def main():
    p = argparse.ArgumentParser(description="Pay matured ALPHA pool credits")
    p.add_argument("--datadir", required=True)
    p.add_argument("--rpcport", type=int, default=8332)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    info = rpc(args.datadir, args.rpcport, "poolinfo")
    wallet = rpc(args.datadir, args.rpcport, "getwalletinfo")
    print(json.dumps({
        "height": rpc(args.datadir, args.rpcport, "getblockcount"),
        "vested_alpha": info.get("vested_alpha"),
        "pending_alpha": info.get("pending_alpha"),
        "paid_total_sats": info.get("paid_total_sats"),
        "wallet_locked": wallet.get("encrypted") and not wallet.get("unlocked_until"),
        "last_payout_error": info.get("last_payout_error"),
    }, indent=2))
    if args.dry_run:
        return 0
    result = rpc(args.datadir, args.rpcport, "poolpayout")
    print(json.dumps(result, indent=2))
    if result.get("wallet_locked") or result.get("last_payout_error"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
