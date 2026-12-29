#!/usr/bin/env python3
"""Import a browser-wallet (JS) hybrid PQ key into a node wallet file.

The website wallet derives ML-DSA keys with its own JS implementation,
so its hybrid address differs from the node's Python-derived one even
for the same seed. This tool takes the PQ public/secret key hex exported
from the browser console and stores it as a pqkeys record alongside the
seed's secp256k1 keys — producing a wallet that can spend the browser
wallet's hybrid (alpha1z...) outputs.

Usage (on the VPS, inside ~/alpha-v2):
    python3 tools/import_pq_wallet.py ~/alpha-mainnet-data/wallet-13lakh-pq.json
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import bip32, bip39, constants
from alpha.wallet import Wallet, WalletKey


def _prompt(msg: str) -> str:
    if sys.stdin.isatty():
        return getpass.getpass(msg)
    sys.stderr.write(msg)
    sys.stderr.flush()
    return sys.stdin.readline().strip()


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("usage: import_pq_wallet.py <output-wallet.json>")
    out = os.path.abspath(os.path.expanduser(sys.argv[1]))
    if os.path.exists(out):
        sys.exit(f"refusing to overwrite existing file: {out}")

    words = _prompt("Recovery phrase (12/24 words): ")
    words = " ".join(words.lower().split())
    ent = bip39.mnemonic_to_entropy(words)
    norm = bip39.entropy_to_mnemonic(ent)
    seed = bip32.seed_from_mnemonic(norm, "")

    pqpk_hex = _prompt("PQ public key hex (pqPk): ").strip()
    pqsk_hex = _prompt("PQ secret key hex (pqSk): ").strip()
    try:
        pqpk = bytes.fromhex(pqpk_hex)
        pqsk = bytes.fromhex(pqsk_hex)
    except ValueError:
        sys.exit("invalid hex — paste the full hex strings")
    if len(pqpk) < 100 or len(pqsk) < 100:
        sys.exit(f"key too short: pk={len(pqpk)}B sk={len(pqsk)}B "
                 "(ML-DSA-65 keys are ~1952B / ~4032B)")

    pass1 = _prompt("Wallet file passphrase (min 8 chars): ")
    pass2 = _prompt("Confirm passphrase: ")
    if pass1 != pass2:
        sys.exit("passphrases do not match")
    if len(pass1) < 8:
        sys.exit("passphrase too short (min 8 chars)")

    w = Wallet(params=constants.MAINNET, path=None)
    w.init_hd_mnemonic(norm)          # seed + secp keys (no disk write)
    root = bip32.HDKey.from_seed(seed)
    secp_pub = WalletKey(
        root.derive("m/86'/0'/0'/0/0").priv, True).pubkey
    w._store_pq({"pubkey": pqpk, "sk": pqsk, "secp": secp_pub})
    w.encrypt(pass1)
    w.path = out
    w.save()
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass

    # show the address this pq record controls
    from alpha import script
    addr = script.extract_destination(
        script.script_p2pq(pqpk, secp_pubkey=secp_pub), constants.MAINNET)
    print("\nWallet created:", out)
    print("Encryption   : Argon2id + AES")
    print("PQ address   :", addr)
    if addr.startswith("alpha1z"):
        print("Looks like a valid hybrid PQ address.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
