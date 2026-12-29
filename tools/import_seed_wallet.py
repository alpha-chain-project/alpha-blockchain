#!/usr/bin/env python3
"""Securely import a BIP39 recovery phrase into a standalone encrypted
Alpha wallet file.

The node's own ``wallet.json`` is NOT touched. The new wallet is written
to the path you choose (e.g. ``wallet-13lakh.json``) and can be swapped
in later when you need to spend from it.

Security properties:
  * mnemonic is read via hidden prompt (never in shell history / argv)
  * wallet is built fully in memory (path=None) so the seed is NEVER
    written to disk in plaintext
  * file is encrypted with Argon2id + AES before the first save
  * output file is chmod 600 and will not overwrite an existing file

Usage (on the VPS, inside ~/alpha-v2):
    python3 tools/import_seed_wallet.py ~/alpha-mainnet-data/wallet-13lakh.json
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants
from alpha.wallet import Wallet


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else "wallet-imported.json"
    out = os.path.abspath(os.path.expanduser(out))
    if os.path.exists(out):
        sys.exit(f"refusing to overwrite existing file: {out}")

    words = getpass.getpass(
        "Recovery phrase (12/24 words, input hidden): ").strip()
    words = " ".join(words.lower().split())
    if len(words.split()) not in (12, 15, 18, 21, 24):
        sys.exit("expected a 12/15/18/21/24-word phrase")

    pass1 = getpass.getpass("Wallet file passphrase (min 8 chars): ")
    pass2 = getpass.getpass("Confirm passphrase: ")
    if pass1 != pass2:
        sys.exit("passphrases do not match")
    if len(pass1) < 8:
        sys.exit("passphrase too short (min 8 chars)")

    # path=None -> save() is a no-op, so nothing plaintext touches disk
    w = Wallet(params=constants.MAINNET, path=None)
    try:
        w.init_hd_mnemonic(words)      # validates BIP39 checksum
    except Exception as e:
        sys.exit(f"invalid recovery phrase: {e}")
    addrs = w.ensure_upgrade_keys()    # derive BIP84/BIP86/hybrid addrs
    w.encrypt(pass1)                   # Argon2id + AES, still no disk write
    w.path = out
    w.save()
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass

    print("\nWallet created:", out)
    print("Encryption   : Argon2id + AES (locked until walletpassphrase)")
    if addrs:
        print("BIP84 bech32 :", addrs.get("bip84"))
        print("BIP86 taproot:", addrs.get("bip86"))
        print("Hybrid PQ    :", addrs.get("hybrid"))
    print("\nTo use it with the node:")
    print("  1. systemctl --user stop alpha-mainnet.service")
    print("  2. mv ~/alpha-mainnet-data/wallet.json ~/alpha-mainnet-data/wallet.json.bak")
    print(f"  3. cp {out} ~/alpha-mainnet-data/wallet.json")
    print("  4. systemctl --user start alpha-mainnet.service")
    print('  5. alpha_cli.py ... walletpassphrase "<passphrase>" 0')
    print("  6. check balance, trade, then swap back if needed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
