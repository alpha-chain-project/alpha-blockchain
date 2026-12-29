#!/usr/bin/env python3
"""Securely import a raw secp256k1 private key into a standalone
encrypted Alpha wallet file.

Accepts: 64-char hex private key (with/without 0x), or WIF
(ALPHA / Bitcoin mainnet / testnet prefixes, compressed or not).

The node's own ``wallet.json`` is NOT touched. Same security model as
import_seed_wallet.py: key is read via hidden prompt and the wallet is
encrypted before the first disk write.

Usage (on the VPS, inside ~/alpha-v2):
    python3 tools/import_privkey_wallet.py ~/alpha-mainnet-data/wallet-trust.json
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants
from alpha.base58 import b58decode_check
from alpha.wallet import (ADDRTYPE_BECH32, ADDRTYPE_LEGACY,
                          ADDRTYPE_P2SH_SEGWIT, ADDRTYPE_TAPROOT,
                          Wallet, WalletKey, wif_decode)

N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364140


def parse_key(raw: str):
    """-> (priv:int, compressed:bool) or raise ValueError."""
    s = raw.strip()
    h = s[2:] if s.lower().startswith("0x") else s
    if len(h) == 64 and all(c in "0123456789abcdefABCDEF" for c in h):
        priv = int(h, 16)
        if not (1 <= priv < N):
            raise ValueError("private key out of range")
        return priv, True
    # WIF: payload = <prefix byte> <32B priv> [0x01 compressed]
    payload = b58decode_check(s)
    if len(payload) not in (33, 34):
        raise ValueError("unrecognized key format")
    if len(payload) == 34:
        if payload[-1] != 1:
            raise ValueError("bad WIF suffix")
        comp = True
    else:
        comp = False
    priv = int.from_bytes(payload[1:33], "big")
    if not (1 <= priv < N):
        raise ValueError("private key out of range")
    return priv, comp


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit("usage: import_privkey_wallet.py <output-wallet.json>")
    out = os.path.abspath(os.path.expanduser(sys.argv[1]))
    if os.path.exists(out):
        sys.exit(f"refusing to overwrite existing file: {out}")

    raw = getpass.getpass("Private key (hex or WIF, input hidden): ")
    try:
        priv, comp = parse_key(raw)
    except Exception as e:
        sys.exit(f"could not parse private key: {e}")

    pass1 = getpass.getpass("Wallet file passphrase (min 8 chars): ")
    pass2 = getpass.getpass("Confirm passphrase: ")
    if pass1 != pass2:
        sys.exit("passphrases do not match")
    if len(pass1) < 8:
        sys.exit("passphrase too short (min 8 chars)")

    w = Wallet(params=constants.MAINNET, path=None)
    k = WalletKey(priv, comp)
    w.keys.append(k)
    w.encrypt(pass1)          # encrypts in memory; save() no-ops (path=None)
    w.path = out
    w.save()
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass

    print("\nWallet created:", out)
    print("Encryption   : Argon2id + AES")
    print("Key controls these addresses:")
    for t in (ADDRTYPE_LEGACY, ADDRTYPE_P2SH_SEGWIT,
              ADDRTYPE_BECH32, ADDRTYPE_TAPROOT):
        try:
            print(f"  {t:>12}: {k.address(t, w.params)}")
        except Exception:
            pass
    print("\nNOTE: a secp256k1 key CANNOT spend hybrid/PQ (alpha1z...) "
          "outputs — those need the ML-DSA key too.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
