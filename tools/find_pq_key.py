#!/usr/bin/env python3
"""Brute-force check whether a target P2PQ address can be derived from
a wallet's HD seed under ANY plausible derivation scheme.

Tries, for each candidate ML-DSA key:
  * pure-PQ commitment   (alg 0x02, keys = pq_pk)
  * hybrid commitment    (alg 0x20, keys = secp_pub || pq_pk)
with secp pubkeys from common BIP32 paths, and pq seeds from:
  * sha256(prefix || hd_seed)          for several prefixes
  * sha256(prefix || hd_seed || i)     for i in 0..999
  * sha256(hd_seed || i)
  * raw hd_seed / sha256(hd_seed)

Usage (on VPS):
    python3 tools/find_pq_key.py <wallet.json> <target-alpha1z-address>
"""

import getpass
import hashlib
import os
import sys


def _prompt(msg: str) -> str:
    """Hidden prompt on a TTY; plain stdin read when piped (nohup-safe)."""
    if sys.stdin.isatty():
        return getpass.getpass(msg)
    sys.stderr.write(msg)
    sys.stderr.flush()
    return sys.stdin.readline().strip()

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import bip32, constants, pqc, script
from alpha.wallet import Wallet, WalletKey
from alpha.utils import sha256d

PREFIXES = [
    b"ALPHA-MLDSA-65-v1",
    b"ALPHA-MLDSA-65",
    b"ALPHA-PQ-v1",
    b"ALPHA-HYBRID-v1",
    b"",
]
SECP_PATHS = [
    "m/86'/0'/0'/0/0", "m/84'/0'/0'/0/0", "m/0'/0'/0",
    "m/44'/0'/0'/0/0", "m/44'/60'/0'/0/0",
]
IDX_RANGE = range(0, 1000)


def commit_for(pqpk: bytes, secp_pub: bytes | None) -> bytes:
    return sha256d(b"ALPHAPQ1" + bytes([
        pqc.HYBRID_SECP256K1_MLDSA65 if secp_pub is not None
        else pqc.ALG_ML_DSA_65]) +
        (secp_pub + pqpk if secp_pub is not None else pqpk))


def main() -> int:
    if len(sys.argv) < 3:
        sys.exit("usage: find_pq_key.py <wallet.json|--mnemonic> <target-address>")
    target = sys.argv[2].strip()
    src = sys.argv[1]

    if src == "--mnemonic":
        words = _prompt(
            "Recovery phrase (12/24 words, input hidden): ").strip()
        from alpha import bip39
        ent = bip39.mnemonic_to_entropy(words)
        norm = bip39.entropy_to_mnemonic(ent)
        seed = bip32.seed_from_mnemonic(norm, "")
        w = None
    else:
        wpath = os.path.abspath(os.path.expanduser(src))
        w = Wallet(params=constants.MAINNET, path=wpath)
        if w.encrypted:
            pw = _prompt("Passphrase: ")
            w.unlock(pw, 3600)
        if not w.hd_seed:
            sys.exit("no HD seed in wallet")
        seed = w.hd_seed
    root = bip32.HDKey.from_seed(seed)

    # resolve target -> expected 32-byte commitment
    target_spk = script.script_for_address(target, constants.MAINNET)
    if not (len(target_spk) == 34 and target_spk[0] == 0x52):
        sys.exit("target is not a P2PQ (alpha1z...) address")
    want = target_spk[2:34]
    print(f"target commitment: {want.hex()}")

    secp_pubs = []
    for p in SECP_PATHS:
        try:
            secp_pubs.append((p, WalletKey(root.derive(p).priv, True).pubkey))
        except Exception:
            pass
    # also every stored wallet key's pubkey
    if w is not None:
        for k in w.all_key_records():
            secp_pubs.append(("wallet-key", k.pubkey))
    print(f"{len(secp_pubs)} secp candidates, scanning pq derivations...")

    def check(pqpk: bytes, tag: str):
        # pure PQ
        if commit_for(pqpk, None) == want:
            print(f"MATCH (pure PQ) via {tag}")
            return True
        for path, pub in secp_pubs:
            if commit_for(pqpk, pub) == want:
                print(f"MATCH (hybrid) via {tag} + secp {path}")
                return True
        return False

    # variant A: sha256(prefix || seed [|| i])
    for pre in PREFIXES:
        base = hashlib.sha256(pre + seed).digest()
        for i in IDX_RANGE:
            if check(_derive(base, i), f"sha256({pre!r}||seed||{i})"):
                return 0
        # also try the un-indexed base itself as raw 32B seed
        if check(_derive(base, None), f"sha256({pre!r}||seed)"):
            return 0
    # variant B: sha256(seed || i)
    for i in IDX_RANGE:
        if check(_derive(hashlib.sha256(seed + i.to_bytes(4, 'big')).digest(), None),
                 f"sha256(seed||{i})"):
            return 0
    # variant C: raw seed / sha256(seed) as pq seed
    if check(_derive(seed, None), "raw hd_seed"):
        return 0
    if check(_derive(hashlib.sha256(seed).digest(), None), "sha256(seed)"):
        return 0
    # variant D: pq_keygen_from_seed on each 32B chunk-style seed
    for pre in PREFIXES:
        if check(pqc.pq_keygen_from_seed(hashlib.sha256(pre + seed).digest())[0],
                 f"key_derive sha256({pre!r}||seed)"):
            return 0
    print("no derivation variant matched")
    return 1


def _derive(material: bytes, idx) -> bytes:
    """Turn arbitrary material into an ML-DSA pubkey via key_derive."""
    from dilithium_py.ml_dsa import ML_DSA_65
    seed32 = hashlib.sha256(material + (idx.to_bytes(4, 'big') if idx is not None else b"")).digest()
    pk, _sk = ML_DSA_65.key_derive(seed32)
    return pk


if __name__ == "__main__":
    sys.exit(main())
