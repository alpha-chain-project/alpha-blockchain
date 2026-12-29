#!/usr/bin/env python3
"""Derive the EVM (BSC/Ethereum) address for every secp256k1 key in an
Alpha wallet file — so you can see which 0x... address a private key or
seed controls on BSC.

Usage (on the VPS, inside ~/alpha-v2):
    python3 tools/wallet_evm_address.py ~/alpha-mainnet-data/wallet-trust.json
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants
from alpha.wallet import Wallet, WalletKey

# -- pure-python keccak-256 (Ethereum uses Keccak, NOT NIST SHA3-256) ------
_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
    0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
    0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
    0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [
    [0, 36, 3, 41, 18],
    [1, 44, 10, 45, 2],
    [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56],
    [27, 20, 39, 8, 14],
]
_MASK = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def _keccak_f(st):
    for rc in _RC:
        # theta
        c = [st[x] ^ st[x + 5] ^ st[x + 10] ^ st[x + 15] ^ st[x + 20]
             for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                st[x + 5 * y] ^= d[x]
        # rho + pi
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(
                    st[x + 5 * y], _ROT[x][y])
        # chi
        for x in range(5):
            for y in range(5):
                st[x + 5 * y] = b[x + 5 * y] ^ (
                    (~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y])
        # iota
        st[0] ^= rc


def keccak256(data: bytes) -> bytes:
    rate = 136  # keccak-256 rate in bytes
    st = [0] * 25
    padded = bytearray(data)
    padded.append(0x01)  # keccak pad (NOT sha3's 0x06)
    while len(padded) % rate != rate - 1:
        padded.append(0)
    padded.append(0x80)
    for off in range(0, len(padded), rate):
        blk = padded[off:off + rate]
        for i in range(rate // 8):
            st[i] ^= int.from_bytes(blk[i * 8:i * 8 + 8], "little")
        _keccak_f(st)
    out = b""
    while len(out) < 32:
        for i in range(rate // 8):
            out += st[i].to_bytes(8, "little")
        if len(out) >= 32:
            break
        _keccak_f(st)
    return out[:32]


def evm_address(priv: int) -> str:
    from alpha import crypto
    pub = crypto.serialize_pubkey(crypto.pubkey_from_privkey(priv), False)
    h = keccak256(pub[1:])[-20:]
    return "0x" + h.hex()


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--key":
        # derive EVM address straight from a raw private key (hex or WIF)
        from getpass import getpass as _gp
        from alpha.base58 import b58decode_check
        raw = _gp("Private key (hex or WIF, input hidden): ").strip()
        h = raw[2:] if raw.lower().startswith("0x") else raw
        if len(h) == 64 and all(c in "0123456789abcdefABCDEF" for c in h):
            priv = int(h, 16)
        else:
            payload = b58decode_check(raw)
            priv = int.from_bytes(payload[1:33], "big")
        print("\nEVM (BSC) address:", evm_address(priv))
        return 0
    if len(sys.argv) < 2:
        sys.exit("usage: wallet_evm_address.py <wallet-file> | --key")
    path = os.path.abspath(os.path.expanduser(sys.argv[1]))
    w = Wallet(params=constants.MAINNET, path=path)
    if w.encrypted:
        pw = getpass.getpass(
            f"Passphrase for {os.path.basename(path)}: ")
        w.unlock(pw, 3600)

    seen = set()
    print("EVM (BSC) addresses controlled by this wallet:\n")
    for k in w.all_key_records():
        a = evm_address(k.priv)
        if a in seen:
            continue
        seen.add(a)
        print(" ", a)
    if w.hd_seed is not None:
        from alpha import bip32
        root = bip32.HDKey.from_seed(w.hd_seed)
        for path_expr in ("m/44'/60'/0'/0/0", "m/44'/60'/0'/0/1",
                          "m/44'/0'/0'/0/0"):
            try:
                node = root.derive(path_expr)
                a = evm_address(node.priv)
                if a not in seen:
                    seen.add(a)
                    print(f"  {path_expr:<18} {a}")
            except Exception:
                pass
    print(f"\n({len(seen)} unique EVM address(es))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
