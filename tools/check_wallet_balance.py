#!/usr/bin/env python3
"""Check the on-chain balance of ANY Alpha wallet file — without stopping
the node and without swapping wallet.json.

Derives the full set of addresses a seed can produce (native m/0'/0'/i
chain plus BIP44/49/84/86 standard paths), then queries the running
node's scantxoutset over localhost RPC.

Usage (on the VPS, inside ~/alpha-v2):
    python3 tools/check_wallet_balance.py ~/alpha-mainnet-data/wallet-13lakh.json
    python3 tools/check_wallet_balance.py ~/alpha-mainnet-data/wallet-trust.json
"""

import getpass
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import bip32, constants, rpc
from alpha.wallet import (ADDRTYPE_BECH32, ADDRTYPE_LEGACY,
                          ADDRTYPE_P2SH_SEGWIT, ADDRTYPE_TAPROOT,
                          Wallet, WalletKey)

# (path_template, [addrtypes], index_range)
SCAN_PATHS = [
    ("m/0'/0'/{i}", [ADDRTYPE_LEGACY, ADDRTYPE_P2SH_SEGWIT,
                     ADDRTYPE_BECH32], range(0, 500)),
    ("m/0'/1'/{i}", [ADDRTYPE_LEGACY, ADDRTYPE_P2SH_SEGWIT,
                     ADDRTYPE_BECH32], range(0, 100)),
    ("m/44'/0'/0'/0/{i}", [ADDRTYPE_LEGACY, ADDRTYPE_BECH32],
     range(0, 100)),
    ("m/49'/0'/0'/0/{i}", [ADDRTYPE_P2SH_SEGWIT], range(0, 100)),
    ("m/84'/0'/0'/0/{i}", [ADDRTYPE_BECH32], range(0, 100)),
    ("m/86'/0'/0'/0/{i}", [ADDRTYPE_TAPROOT], range(0, 100)),
]

BATCH = 400


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("usage: check_wallet_balance.py <wallet-file> "
                 "[--datadir DIR] [--rpcport PORT]")
    wpath = os.path.abspath(os.path.expanduser(sys.argv[1]))
    datadir = os.path.expanduser(
        sys.argv[sys.argv.index("--datadir") + 1]
        if "--datadir" in sys.argv else "~/alpha-mainnet-data")
    rpcport = int(sys.argv[sys.argv.index("--rpcport") + 1]
                  if "--rpcport" in sys.argv else 8332)

    w = Wallet(params=constants.MAINNET, path=wpath)
    if w.encrypted:
        pw = getpass.getpass(f"Passphrase for {os.path.basename(wpath)}: ")
        w.unlock(pw, 3600)
    if not w.hd_seed:
        sys.exit("wallet has no HD seed — cannot derive addresses")

    root = bip32.HDKey.from_seed(w.hd_seed)
    addrs = set()
    for tmpl, types, idxs in SCAN_PATHS:
        for i in idxs:
            node = root.derive(tmpl.format(i=i))
            wk = WalletKey(node.priv, True)
            for t in types:
                try:
                    addrs.add(wk.address(t, w.params))
                except Exception:
                    pass
    # include the wallet's own recorded addresses too
    try:
        for a in w.addresses():
            addrs.add(a)
    except Exception:
        pass
    addrs = sorted(addrs)
    print(f"derived {len(addrs)} candidate addresses, scanning UTXO set...")

    auth = rpc.get_cookie(datadir)
    totals = defaultdict(float)
    hits = []
    for off in range(0, len(addrs), BATCH):
        chunk = addrs[off:off + BATCH]
        res = rpc.call("127.0.0.1", rpcport, "scantxoutset",
                       ["start", chunk], auth=auth)
        for u in res.get("unspents", []):
            totals[u.get("address") or "?"] += u["amount"]
            hits.append(u)
        print(f"  scanned {min(off + BATCH, len(addrs))}/{len(addrs)}")

    grand = sum(totals.values())
    print(f"\n=== {os.path.basename(wpath)} ===")
    for a, amt in sorted(totals.items(), key=lambda x: -x[1]):
        print(f"  {amt:>15,.8f} ALPHA  {a}")
    print(f"  {'TOTAL':>15}  {grand:,.8f} ALPHA  ({len(hits)} UTXOs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
