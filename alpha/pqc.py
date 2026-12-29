"""Post-quantum signatures for Alpha — ML-DSA (FIPS 204) + hybrid mode.

Quantum-safety layer:

  * ``ml_dsa_65`` — NIST FIPS 204 lattice signature (Dilithium round-3
    parameter set). Quantum-resistant under Module-LWE assumptions.
  * ``ml_dsa_44`` / ``ml_dsa_87`` — same scheme, smaller/larger params.
  * ``slh_dsa_*`` — NIST FIPS 205 hash-based signatures, exposed for
    high-value/vault use cases where signature size doesn't matter.
  * HYBRID mode — ``secp256k1 ECDSA || ML-DSA-65`` concatenated; BOTH
    halves must verify. Protects against Shor's algorithm (breaks ECC)
    AND any future cryptanalytic break of ML-DSA itself — the attacker
    would need to break both families simultaneously.

Crypto-agility: every PQ artefact is tagged with a 1-byte algorithm ID
(:data:`ALG_ML_DSA_65` etc.) so new schemes can be added via soft
upgrade without breaking old nodes.

Requires the ``pqcrypto`` package (liboqs bindings). Nodes without it
raise :class:`PQUnavailable` — callers should treat that as "legacy
nodes can't validate PQ spends", never as a verification pass.
"""

from . import crypto
from .utils import sha256d

# -- algorithm IDs (versioned for future upgrades) ---------------------------
ALG_ML_DSA_44 = 0x01
ALG_ML_DSA_65 = 0x02
ALG_ML_DSA_87 = 0x03
ALG_SLH_DSA_SHA2_128S = 0x10
HYBRID_SECP256K1_MLDSA65 = 0x20   # ECDSA(64B r||s) || ML-DSA-65 sig

# -- sizes --------------------------------------------------------------------
ML_DSA_65_PK_LEN = 1952
ML_DSA_65_SK_LEN = 4032
ML_DSA_65_SIG_LEN = 3309
ECDSA_COMPACT_SIG_LEN = 64        # r || s, 32 bytes each
HYBRID_SIG_LEN = ECDSA_COMPACT_SIG_LEN + ML_DSA_65_SIG_LEN


class PQUnavailable(RuntimeError):
    """pqcrypto/liboqs not installed on this node."""


def _ml_dsa(param: str = "65"):
    try:
        if param == "44":
            from pqcrypto.sign import ml_dsa_44 as m
        elif param == "87":
            from pqcrypto.sign import ml_dsa_87 as m
        else:
            from pqcrypto.sign import ml_dsa_65 as m
        return m
    except ImportError as e:
        raise PQUnavailable(
            "pqcrypto package required for post-quantum signatures "
            "(pip install pqcrypto)") from e


def pq_available() -> bool:
    try:
        _ml_dsa()
        return True
    except PQUnavailable:
        return False


# -- ML-DSA primitives ---------------------------------------------------------
def pq_keygen(param: str = "65") -> tuple[bytes, bytes]:
    """-> (public_key, secret_key) bytes."""
    m = _ml_dsa(param)
    return m.keygen()


def pq_keygen_from_seed(seed32: bytes, param: str = "65") -> tuple[bytes, bytes]:
    """Deterministic ML-DSA keypair from a 32-byte seed.

    The same seed must restore the same hybrid address from the 12 words.
    Signatures stay compatible with pqcrypto / liboqs verification.
    """
    if len(seed32) != 32:
        raise ValueError("ML-DSA seed must be 32 bytes")
    if param != "65":
        raise ValueError("seed keygen is defined for ML-DSA-65")
    try:
        from dilithium_py.ml_dsa import ML_DSA_65
    except ImportError as e:
        raise PQUnavailable(
            "dilithium-py is required to restore a hybrid wallet from seed"
        ) from e
    pk, sk = ML_DSA_65.key_derive(seed32)
    if len(pk) != ML_DSA_65_PK_LEN or len(sk) != ML_DSA_65_SK_LEN:
        raise RuntimeError("unexpected ML-DSA-65 key size")
    return pk, sk


def pq_sign(sk: bytes, msg: bytes, param: str = "65",
            context: bytes = b"") -> bytes:
    """Sign msg (any bytes; we sha256d it first for a fixed 32B digest)."""
    m = _ml_dsa(param)
    digest = sha256d(msg) if len(msg) != 32 else msg
    return m.sign(sk, digest, context=context or None)


def pq_verify(pk: bytes, msg: bytes, sig: bytes, param: str = "65",
              context: bytes = b"") -> bool:
    m = _ml_dsa(param)
    digest = sha256d(msg) if len(msg) != 32 else msg
    try:
        m.verify(pk, digest, sig, context=context or None)
        return True
    except Exception:
        return False


# -- hybrid (secp256k1 ECDSA + ML-DSA-65) -------------------------------------
def _ecdsa_compact(priv: int, msg32: bytes) -> bytes:
    r, s = crypto.ecdsa_sign(msg32, priv)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _ecdsa_verify_compact(pubkey: bytes, msg32: bytes,
                          compact: bytes) -> bool:
    if len(compact) != ECDSA_COMPACT_SIG_LEN:
        return False
    r = int.from_bytes(compact[:32], "big")
    s = int.from_bytes(compact[32:], "big")
    return crypto.ecdsa_verify(msg32, (r, s), pubkey)


def hybrid_sign(privkey: int, pq_sk: bytes, msg32: bytes) -> bytes:
    """ECDSA compact sig || ML-DSA-65 sig over the same 32-byte digest."""
    if len(msg32) != 32:
        raise ValueError("hybrid_sign expects a 32-byte digest")
    ecdsa_part = _ecdsa_compact(privkey, msg32)
    pq_part = pq_sign(pq_sk, msg32)
    return ecdsa_part + pq_part


def hybrid_verify(pubkey: bytes, pq_pk: bytes, msg32: bytes,
                  sig: bytes) -> bool:
    """Both halves must verify — quantum attacker needs BOTH breaks."""
    if len(msg32) != 32 or len(sig) != HYBRID_SIG_LEN:
        return False
    if not _ecdsa_verify_compact(pubkey, msg32, sig[:64]):
        return False
    return pq_verify(pq_pk, msg32, sig[64:])


def hybrid_pubkey_size() -> int:
    return ML_DSA_65_PK_LEN
