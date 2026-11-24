"""BIP39 mnemonic generation and verification.

Entropy -> words (with checksum) and words -> entropy (checksum
verified). The 2048-word English list lives in bip39_words.py;
seed derivation (PBKDF2) is in bip32.seed_from_mnemonic.
"""

import hashlib
import secrets

from .bip39_words import WORDS, WORD_TO_INDEX

# BIP39: entropy 128-256 bits (multiple of 32), checksum = ENT/32 bits
VALID_ENTROPY = (16, 20, 24, 28, 32)


def _bits_to_indices(bitstr: str) -> list:
    return [int(bitstr[i:i + 11], 2) for i in range(0, len(bitstr), 11)]


def entropy_to_mnemonic(entropy: bytes) -> str:
    """Raw entropy bytes -> BIP39 mnemonic sentence."""
    n = len(entropy) * 8
    if n not in (e * 8 for e in VALID_ENTROPY):
        raise ValueError("entropy must be 128-256 bits, multiple of 32")
    cs_bits = n // 32
    checksum = hashlib.sha256(entropy).digest()[0] >> (8 - cs_bits)
    bitstr = bin(int.from_bytes(entropy, "big"))[2:].zfill(n)
    bitstr += format(checksum, f"0{cs_bits}b")
    return " ".join(WORDS[i] for i in _bits_to_indices(bitstr))


def mnemonic_to_entropy(words: str) -> bytes:
    """Mnemonic -> entropy bytes. Raises on bad word or checksum."""
    parts = words.strip().lower().split()
    if len(parts) not in (12, 15, 18, 21, 24):
        raise ValueError("mnemonic must be 12/15/18/21/24 words")
    try:
        idx = [WORD_TO_INDEX[w] for w in parts]
    except KeyError as e:
        raise ValueError(f"word not in BIP39 list: {e}")
    bitstr = "".join(format(i, "011b") for i in idx)
    n_bits = len(bitstr)
    ent_bits = n_bits * 32 // 33
    ent_bytes = ent_bits // 8
    entropy = int(bitstr[:ent_bits], 2).to_bytes(ent_bytes, "big")
    cs_bits = n_bits - ent_bits
    expect = int(bitstr[ent_bits:], 2)
    actual = hashlib.sha256(entropy).digest()[0] >> (8 - cs_bits)
    if expect != actual:
        raise ValueError("mnemonic checksum mismatch")
    return entropy


def generate(entropy_bytes: int = 16) -> tuple:
    """Fresh mnemonic + entropy. Returns (mnemonic, entropy_bytes)."""
    if entropy_bytes not in VALID_ENTROPY:
        raise ValueError("entropy must be one of 16/20/24/28/32 bytes")
    entropy = secrets.token_bytes(entropy_bytes)
    return entropy_to_mnemonic(entropy), entropy


def validate(words: str) -> bool:
    try:
        mnemonic_to_entropy(words)
        return True
    except (ValueError, KeyError):
        return False
