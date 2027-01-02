"""pos — hybrid PoS finality layer (Phase 6 v2).

Honest scope: this is a *finality/checkpoint + reward-accounting* layer on
top of the PoW chain, not a full PoS block-production consensus. PoW still
produces every block; validators attest to checkpoints (gossiped or
committed inside blocks) and a finalized checkpoint cannot be reverted by
an ordinary PoW reorganization.

What v2 implements (deterministic, consensus-adjacent, journaled):
  * Validator registry — pubkey registration via OP_RETURN ("POS" payload).
  * Bond = open CLTV stake positions (alpha/staking.py stake_spk) owned by
    hash160(validator pubkey). Bond weight is real locked UTXO value.
  * Signed attestations — domain-separated ECDSA over (network magic,
    checkpoint height, block hash). Replay-safe across networks/heights.
    Delivered via "posvote" P2P gossip OR committed in blocks through
    POSV OP_RETURN outputs (consensus-visible, reorg-journaled).
  * Stake-weighted quorum: 2/3 of eligible bonded stake finalizes a
    checkpoint (block hash at height H, H % interval == 0).
  * Finality guard: Blockchain._activate consults is_reorg_safe(); a reorg
    that would disconnect a finalized checkpoint is rejected.
  * Reward split (consensus-enforced when params.validator_pool_spk is
    set): coinbase must pay pos_subsidy_share_bps of subsidy +
    pos_fee_share_bps of fees to the pool script. Off by default.
  * Equivocation slashing: two different attested hashes at the same
    checkpoint height from one validator = slashable; permanent exclusion
    + confiscation accounting (confiscated_sats). On-chain bond seizure
    still needs a consensus bond type (Phase 6d).
  * Inactivity tracking + unbonding-delay weight exclusion.
  * Journal/undo per block height so reorgs restore registry/bond/vote
    state; slashing itself is permanent across reorgs (evidence is
    objective).

Known limitations (documented, not hidden):
  * PoW mines all blocks; PoS is a finality/attestation layer only.
  * Bond seizure pays the pool at bond *unlock* (CLTV delay) — instant
    seizure is impossible under bare-CLTV bond scripts.
  * Reward claims (OP_CLAIM) are pool-funded and audited on-chain, but
    the pool UTXO is plain P2PKH so the pool key co-signs claims.
  * Key rotation (OP_ROTATE) moves rewards + delegated weight; the
    bond owner's on-chain pkh cannot change, so weight follows via the
    inherited `bond_pkh` — documented in _apply_rotate.
  * Long-range recovery: fresh nodes MUST sync from genesis or verify
    finalized checkpoints out-of-band (see AUDIT_READINESS.md §LRP).

Wire formats
------------
OP_RETURN registration payload (single push):
    "POS" | version(1)=1 | op(1) | data
    op 0x01 REGISTER:   pubkey(33, compressed)
    op 0x02 UNREGISTER: (empty)

Attestation (posvote P2P payload / posevidence hex):
    pubkey(33) | height u32 LE | blockhash(32) | siglen u8 | sig DER
Signed digest = sha256d(VOTE_DOMAIN | network_magic u32 LE |
                        height u32 LE | blockhash)

Committed attestations (POSV OP_RETURN output inside any block tx):
    "POS" | ver(1)=1 | OP_VOTES(0x03) | repeat( len u16 LE | attestation )

Reward claims (OP_CLAIM output inside any tx):
    "POS" | ver(1)=1 | OP_CLAIM(0x04) | pubkey(33) | amount u64 LE |
    claimant_pkh(20) | siglen u8 | sig DER
    Signed digest = sha256d(CLAIM_DOMAIN | magic u32 LE | pubkey |
                            amount | claimant_pkh). Pool-funded,
    reward-capped, destination-bound — see find_pos_claims().

Key rotation (OP_ROTATE output inside any tx):
    "POS" | ver(1)=1 | OP_ROTATE(0x05) | old_pub(33) | new_pub(33) |
    siglen u8 | sig DER
    Signed by the OLD key — see find_pos_rotates(). Rewards and
    delegated bond weight follow; self-bonded weight does not.
"""

import json
import os
import struct

from . import crypto, script as _script, utils
from .utils import (encode_script_num, hash160, hash_to_hex, sha256d)

MAGIC = b"POS"
VERSION = 1
OP_REGISTER = 0x01
OP_BOND = 0x02        # consensus bond position (slashable)
OP_VOTES = 0x03      # committed attestations carried inside a block
OP_CLAIM = 0x04      # validator reward claim (on-chain payout)
OP_ROTATE = 0x05     # validator key rotation (old key signs)
OP_CLAIMD = 0x06     # delegator reward claim (on-chain payout)
OP_REGISTER_PQ = 0x07  # bind an ML-DSA pubkey to a registered validator
# No unregister op: exiting = unstake (bond drops below min_bond and the
# validator becomes ineligible automatically). Slashing is permanent.


def posbond_spk(unlock_height: int) -> bytes:
    """Bare-CLTV consensus bond output: `<unlock> CLTV`.

    Anyone-can-spend once tx.locktime >= unlock_height — BUT the
    consensus rule in Blockchain._connect_block restricts spend outputs
    to the bond owner's p2pkh/p2wpkh, or to validator_pool_spk when the
    owner is slashed (confiscation). The owner never needs to sign, so a
    slashed bond can actually be seized; an un-slashed bond cannot be
    stolen because consensus forces proceeds back to the owner.
    """
    return (_script.push_data(encode_script_num(unlock_height))
            + bytes([_script.OP_CHECKLOCKTIMEVERIFY]))


def encode_bond(unlock_height: int, pkh: bytes,
                delegate_pub: bytes | None = None) -> bytes:
    """POSBOND payload. `pkh` = funder/owner (unstake destination);
    optional `delegate_pub` (33B compressed) attributes the bond's
    voting weight to that validator instead of the funder's own
    validator identity (delegation)."""
    body = struct.pack("<I", unlock_height) + pkh
    if delegate_pub is not None:
        body += delegate_pub
    return MAGIC + bytes([VERSION, OP_BOND]) + body

VOTE_DOMAIN = b"ALPHA-POS-VOTE-v1\x00"

QUORUM_NUM = 2      # 2/3 of eligible bonded stake
QUORUM_DEN = 3


def pool_share(params, subsidy: int, fees: int,
               height: int | None = None) -> int:
    """Validator pool share of a block reward (sats).

    Single source of truth used by BOTH the coinbase builder
    (miner.create_coinbase) and the consensus check
    (Blockchain._connect_block) so the two can never diverge.
    Returns 0 when no pool script is configured, and also before
    `pos_pool_activation_height` so a live chain can turn the split
    on without invalidating blocks that paid the miner 100%.
    """
    if getattr(params, "validator_pool_spk", None) is None:
        return 0
    act = int(getattr(params, "pos_pool_activation_height", 0) or 0)
    if act and (height is None or height < act):
        return 0
    return (subsidy * getattr(params, "pos_subsidy_share_bps", 0) // 10000
            + fees * getattr(params, "pos_fee_share_bps", 0) // 10000)


def light_share(params, subsidy: int,
                height: int | None = None) -> int:
    """Light-client pool share of a block SUBSIDY (sats).

    Same single-source-of-truth pattern as pool_share(): used by both
    miner.create_coinbase and Blockchain._connect_block. Shares only the
    subsidy (never fees) and stays 0 before light_pool_activation_height
    so a live chain can activate it without invalidating old blocks.
    """
    if getattr(params, "light_pool_spk", None) is None:
        return 0
    act = int(getattr(params, "light_pool_activation_height", 0) or 0)
    if act and (height is None or height < act):
        return 0
    return subsidy * getattr(params, "light_pool_share_bps", 0) // 10000


def encode_register(pubkey: bytes) -> bytes:
    return MAGIC + bytes([VERSION, OP_REGISTER]) + pubkey


# ---------------------------------------------------------------------------
# post-quantum validator binding (OP_REGISTER_PQ) + hybrid attestations
# ---------------------------------------------------------------------------
# A validator keeps its secp256k1 identity (registry, bond, rewards,
# committee) and binds ONE ML-DSA key via OP_REGISTER_PQ. Hybrid
# attestations then carry BOTH signatures — a quantum attacker must
# break secp256k1 AND ML-DSA to forge a vote.
#
# OP_REGISTER_PQ payload:
#   "POS" | ver | op | secp_pub(33) | alg_id(1) | pq_pk
#
# PQ attestation v2 (hybrid only — PQ-only validator identity is a
# documented follow-up):
#   0x00 | alg_id(0x20) | secp_pub(33) | pq_pk | height u32 LE |
#   blockhash(32) | hybrid_sig(3373 = ecdsa_compact 64 || mldsa 3309)
PQ_VOTE_MARKER = 0x00
VOTE_PQ_DOMAIN = b"ALPHA-POS-VOTE-PQ-v1\x00"


def encode_register_pq(pubkey: bytes, pq_pk: bytes,
                       alg: int = 0x02) -> bytes:
    return (MAGIC + bytes([VERSION, OP_REGISTER_PQ]) + pubkey
            + bytes([alg]) + pq_pk)


def parse_register_pq(arg: bytes):
    """-> (secp_pub, alg_id, pq_pk) or None."""
    if len(arg) < 34:
        return None
    pub, alg, pq_pk = arg[:33], arg[33], arg[34:]
    try:
        crypto.parse_pubkey(pub)
    except ValueError:
        return None
    if alg not in (0x01, 0x02, 0x03) or len(pq_pk) == 0:
        return None
    return pub, alg, pq_pk


def find_pos_register_pq(tx) -> list:
    """All OP_REGISTER_PQ bindings carried by this tx."""
    out = []
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) != 2 or ops[1].data is None:
            continue
        p = parse_payload(ops[1].data)
        if p is not None and p[0] == OP_REGISTER_PQ:
            out.append(parse_register_pq(p[1]))
    return out


def vote_pq_digest(params, height: int, block_hash: bytes) -> bytes:
    return sha256d(VOTE_PQ_DOMAIN
                   + struct.pack("<I", params.network_magic)
                   + struct.pack("<I", height)
                   + block_hash)


def make_vote_pq(secp_priv: int, pq_sk: bytes, pq_pk: bytes,
                 params, height: int, block_hash: bytes) -> bytes:
    """Hybrid attestation: secp256k1 ECDSA + ML-DSA-65 over the PQ digest."""
    from . import pqc
    pub = crypto.serialize_pubkey(crypto.pubkey_from_privkey(secp_priv),
                                  True)
    digest = vote_pq_digest(params, height, block_hash)
    sig = pqc.hybrid_sign(secp_priv, pq_sk, digest)
    return (bytes([PQ_VOTE_MARKER, 0x20]) + pub + pq_pk
            + struct.pack("<I", height) + block_hash + sig)


def parse_vote_pq(raw: bytes):
    """-> (secp_pub, pq_pk, height, block_hash, sig) or None."""
    from . import pqc
    if len(raw) < 2 or raw[0] != PQ_VOTE_MARKER:
        return None
    alg = raw[1]
    if alg != 0x20:                      # hybrid ML-DSA-65 only (v1)
        return None
    pklen = pqc.ML_DSA_65_PK_LEN
    need = 2 + 33 + pklen + 4 + 32 + pqc.HYBRID_SIG_LEN
    if len(raw) != need:
        return None
    off = 2
    pub, pq_pk = raw[off:off + 33], raw[off + 33:off + 33 + pklen]
    off += 33 + pklen
    height = struct.unpack("<I", raw[off:off + 4])[0]
    bh = raw[off + 4:off + 36]
    sig = raw[off + 36:]
    try:
        crypto.parse_pubkey(pub)
    except ValueError:
        return None
    return pub, pq_pk, height, bh, sig


def verify_vote_pq(params, raw: bytes) -> bool:
    """Crypto-only check (registry binding is enforced by PosDB)."""
    p = parse_vote_pq(raw)
    if p is None:
        return False
    pub, pq_pk, height, bh, sig = p
    from . import pqc
    return pqc.hybrid_verify(pub, pq_pk,
                             vote_pq_digest(params, height, bh), sig)


MAX_COMMITTED_VOTES = 64          # per OP_RETURN payload
MAX_VOTE_PAYLOAD_BYTES = 1 << 20  # sanity cap (block weight limits anyway)


def parse_payload(data: bytes):
    """Return (op, arg_bytes) for a POS OP_RETURN payload, else None."""
    if not data or data[:3] != MAGIC or len(data) < 5 \
            or data[3] != VERSION:
        return None
    op = data[4]
    if op == OP_REGISTER and len(data) == 5 + 33:
        return op, data[5:38]
    if op == OP_BOND and len(data) in (5 + 4 + 20, 5 + 4 + 20 + 33):
        return op, data[5:]
    if op == OP_VOTES:
        return op, data[5:]
    if op in (OP_CLAIM, OP_CLAIMD):
        return op, data[5:]
    if op == OP_ROTATE and len(data) >= 5 + 66 + 1:
        # old_pub(33) | new_pub(33) | siglen u8 | sig DER — sig length
        # is variable; parse_rotate enforces exact structure.
        return op, data[5:]
    if op == OP_REGISTER_PQ and len(data) >= 5 + 33 + 1 + 256:
        return op, data[5:]
    return None


def encode_votes_payload(votes: list) -> bytes:
    """Serialize committed attestations for an OP_RETURN output.

    Wire: "POS" | ver | OP_VOTES | repeat( len u16 LE | vote bytes ).
    Each vote is self-delimiting (see parse_vote), so no count is needed.
    """
    body = b"".join(len(v).to_bytes(2, "little") + v for v in votes)
    return MAGIC + bytes([VERSION, OP_VOTES]) + body


def iter_committed_votes(arg: bytes):
    """Yield raw vote blobs from a POSV payload body."""
    off = 0
    n = 0
    while off + 2 <= len(arg) and n < MAX_COMMITTED_VOTES:
        ln = int.from_bytes(arg[off:off + 2], "little")
        off += 2
        if ln == 0 or off + ln > len(arg):
            return
        yield arg[off:off + ln]
        off += ln
        n += 1


def find_pos_payload(tx):
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) == 2 and ops[1].data is not None:
            p = parse_payload(ops[1].data)
            if p is not None and p[0] == OP_REGISTER:
                return p
    return None


def find_pos_bond(tx):
    """-> (unlock_height, owner_pkh, delegate_pub|None) for a POS BOND
    payload, else None."""
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) == 2 and ops[1].data is not None:
            p = parse_payload(ops[1].data)
            if p is not None and p[0] == OP_BOND:
                arg = p[1]
                unlock = struct.unpack("<I", arg[:4])[0]
                pkh = arg[4:24]
                delegate = arg[24:57] or None
                return unlock, pkh, delegate
    return None


def find_pos_votes(tx):
    """Yield every committed attestation carried by this tx's POSV
    OP_RETURN outputs."""
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) != 2 or ops[1].data is None:
            continue
        p = parse_payload(ops[1].data)
        if p is None or p[0] != OP_VOTES \
                or len(p[1]) > MAX_VOTE_PAYLOAD_BYTES:
            continue
        yield from iter_committed_votes(p[1])


# ---------------------------------------------------------------------------
# attestations
# ---------------------------------------------------------------------------
def vote_digest(params, height: int, block_hash: bytes) -> bytes:
    return sha256d(VOTE_DOMAIN
                   + struct.pack("<I", params.network_magic)
                   + struct.pack("<I", height)
                   + block_hash)


def make_vote(privkey: int, params, height: int, block_hash: bytes) -> bytes:
    """Build a serialized attestation for `block_hash` at `height`."""
    pub = crypto.serialize_pubkey(crypto.pubkey_from_privkey(privkey), True)
    sig = crypto.ecdsa_sign_der(vote_digest(params, height, block_hash),
                                privkey)
    return (pub + struct.pack("<I", height) + block_hash
            + bytes([len(sig)]) + sig)


def parse_vote(raw: bytes):
    """-> (pubkey, height, block_hash, sig) or None."""
    if len(raw) < 70:
        return None
    pub, height_b, bh = raw[:33], raw[33:37], raw[37:69]
    siglen = raw[69]
    if siglen == 0 or 70 + siglen != len(raw):
        return None
    sig = raw[70:]
    try:
        crypto.parse_pubkey(pub)
    except ValueError:
        return None
    return pub, struct.unpack("<I", height_b)[0], bh, sig


def verify_vote(params, raw: bytes) -> bool:
    p = parse_vote(raw)
    if p is None:
        return False
    pub, height, bh, sig = p
    return crypto.ecdsa_verify(vote_digest(params, height, bh), sig, pub)


# ---------------------------------------------------------------------------
# reward claims (POSR / OP_CLAIM)
# ---------------------------------------------------------------------------
# A claim lets a validator atomically collect accrued `rewards[pub]`:
#   "POS" | ver | OP_CLAIM | pubkey(33) | amount u64 LE |
#   claimant_pkh(20) | siglen u8 | sig DER
# Signed digest binds validator + amount + destination, so a claim can
# never be redirected or replayed for a different payout.
#
# Consensus rules (Blockchain._connect_block):
#   * claim tx must spend at least one validator_pool_spk UTXO
#     (claims are funded by the reward pool, never minted)
#   * signature must verify; validator must be registered & un-slashed
#   * cumulative claims per block may not exceed accrued rewards
#   * tx must pay >= amount to the signed claimant's p2pkh/p2wpkh
# Honest limit: the pool UTXO is a plain P2PKH, so the pool key still
# co-signs claims — this makes distribution atomic + auditable on-chain,
# not fully trustless (a covenant pool script is not expressible in
# this script system).
CLAIM_DOMAIN = b"ALPHA-POS-CLAIM-v1\x00"


def claim_digest(params, pub: bytes, amount: int, pkh: bytes) -> bytes:
    return sha256d(CLAIM_DOMAIN
                   + struct.pack("<I", params.network_magic)
                   + pub + struct.pack("<Q", amount) + pkh)


def encode_claim(privkey: int, params, amount: int,
                 claimant_pkh: bytes) -> bytes:
    pub = crypto.serialize_pubkey(
        crypto.pubkey_from_privkey(privkey), True)
    sig = crypto.ecdsa_sign_der(
        claim_digest(params, pub, amount, claimant_pkh), privkey)
    return (MAGIC + bytes([VERSION, OP_CLAIM]) + pub
            + struct.pack("<Q", amount) + claimant_pkh
            + bytes([len(sig)]) + sig)


def parse_claim(arg: bytes):
    """-> (pubkey, amount, claimant_pkh, sig) or None."""
    if len(arg) < 33 + 8 + 20 + 1:
        return None
    pub, amount_b, pkh = arg[:33], arg[33:41], arg[41:61]
    siglen = arg[61]
    if siglen == 0 or 62 + siglen != len(arg):
        return None
    try:
        crypto.parse_pubkey(pub)
    except ValueError:
        return None
    amount = struct.unpack("<Q", amount_b)[0]
    if amount == 0:
        return None
    return pub, amount, pkh, arg[62:]


def verify_claim(params, pub: bytes, amount: int,
                 pkh: bytes, sig: bytes) -> bool:
    return crypto.ecdsa_verify(
        claim_digest(params, pub, amount, pkh), sig, pub)


# ---------------------------------------------------------------------------
# delegator reward claims (OP_CLAIMD)
# ---------------------------------------------------------------------------
# Same wire layout as OP_CLAIM but a distinct domain + opcode, so a
# validator claim can never be replayed as a delegator claim (or vice
# versa). The "pubkey" is the BOND OWNER's key: consensus derives
# owner_pkh = hash160(pub) and pays from delegator_rewards[owner_pkh].
# The delegator need NOT be a registered validator.
CLAIMD_DOMAIN = b"ALPHA-POS-CLAIMD-v1\x00"


def claimd_digest(params, pub: bytes, amount: int, pkh: bytes) -> bytes:
    return sha256d(CLAIMD_DOMAIN
                   + struct.pack("<I", params.network_magic)
                   + pub + struct.pack("<Q", amount) + pkh)


def verify_claimd(params, pub: bytes, amount: int,
                  pkh: bytes, sig: bytes) -> bool:
    return crypto.ecdsa_verify(
        claimd_digest(params, pub, amount, pkh), sig, pub)


def encode_claimd(privkey: int, params, amount: int,
                  claimant_pkh: bytes) -> bytes:
    """OP_CLAIMD payload — delegator reward claim. `pubkey` inside is the
    bond owner's key; consensus resolves rewards by hash160(pub)."""
    pub = crypto.serialize_pubkey(
        crypto.pubkey_from_privkey(privkey), True)
    sig = crypto.ecdsa_sign_der(
        claimd_digest(params, pub, amount, claimant_pkh), privkey)
    return (MAGIC + bytes([VERSION, OP_CLAIMD]) + pub
            + struct.pack("<Q", amount) + claimant_pkh
            + bytes([len(sig)]) + sig)


def find_pos_claims(tx) -> list:
    """-> list with one entry per claim payload (OP_CLAIM or OP_CLAIMD):
    (pub, amount, pkh, sig, is_delegator) — or None when malformed."""
    out = []
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) != 2 or ops[1].data is None:
            continue
        p = parse_payload(ops[1].data)
        if p is None or p[0] not in (OP_CLAIM, OP_CLAIMD):
            continue
        parsed = parse_claim(p[1])
        out.append(None if parsed is None
                   else parsed + (p[0] == OP_CLAIMD,))
    return out


# ---------------------------------------------------------------------------
# key rotation (OP_ROTATE)
# ---------------------------------------------------------------------------
# "POS" | ver | OP_ROTATE | old_pub(33) | new_pub(33) | siglen u8 | sig DER
# Signed by the OLD key over sha256d(ROTATE_DOMAIN | magic | old | new).
# Effect (journaled, reorg-safe): old record -> inactive with
# rotated_to; new record created; accrued rewards move to the new key;
# POSBOND positions delegated to the old key are re-delegated to the
# new key. Self-bonded (pkh) weight does NOT follow — the bond owner
# pkh is fixed on-chain, so those positions must be re-delegated by
# their funders (documented limitation).
ROTATE_DOMAIN = b"ALPHA-POS-ROTATE-v1\x00"


def rotate_digest(params, old_pub: bytes, new_pub: bytes) -> bytes:
    return sha256d(ROTATE_DOMAIN
                   + struct.pack("<I", params.network_magic)
                   + old_pub + new_pub)


def encode_rotate(old_priv: int, params, new_pub: bytes) -> bytes:
    old_pub = crypto.serialize_pubkey(
        crypto.pubkey_from_privkey(old_priv), True)
    sig = crypto.ecdsa_sign_der(
        rotate_digest(params, old_pub, new_pub), old_priv)
    return (MAGIC + bytes([VERSION, OP_ROTATE]) + old_pub + new_pub
            + bytes([len(sig)]) + sig)


def parse_rotate(arg: bytes):
    """-> (old_pub, new_pub, sig) or None."""
    if len(arg) < 66 + 1:
        return None
    old_pub, new_pub = arg[:33], arg[33:66]
    siglen = arg[66]
    if siglen == 0 or 67 + siglen != len(arg):
        return None
    for pk in (old_pub, new_pub):
        try:
            crypto.parse_pubkey(pk)
        except ValueError:
            return None
    return old_pub, new_pub, arg[67:]


def verify_rotate(params, old_pub: bytes, new_pub: bytes,
                  sig: bytes) -> bool:
    return crypto.ecdsa_verify(
        rotate_digest(params, old_pub, new_pub), sig, old_pub)


def find_pos_rotates(tx) -> list:
    """-> list of (old_pub, new_pub, sig) or None per OP_ROTATE."""
    out = []
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) != 2 or ops[1].data is None:
            continue
        p = parse_payload(ops[1].data)
        if p is None or p[0] != OP_ROTATE:
            continue
        out.append(parse_rotate(p[1]))
    return out


# ---------------------------------------------------------------------------
# PosDB — indexed validator/finality state
# ---------------------------------------------------------------------------
class PosDB:
    def __init__(self, params, chain, data_dir: str | None = None):
        self.params = params
        self.chain = chain
        self.data_dir = data_dir
        self.enabled = bool(getattr(params, "pos_enabled", False))
        self.interval = int(getattr(params, "pos_checkpoint_interval", 0)
                            or 0)
        self.min_bond = int(getattr(params, "pos_min_bond", 0) or 0)
        self.window = int(getattr(params, "pos_finality_window", 0)
                          or (self.interval * 20 if self.interval else 0))

        # bond accounting (rebuilt by chain replay)
        self.positions: dict[tuple, dict] = {}   # (txid,vout) -> {pkh,amount,unlock}
        self.bonded: dict[bytes, int] = {}       # owner pkh -> total locked sats
        # unbonding delay: stake that can be withdrawn within this many
        # blocks does NOT count toward voting weight
        self.unbond_delay = int(
            getattr(params, "pos_unbonding_delay", 0) or 0)
        # committee sampling: 0 = every eligible validator counts;
        # N > 0 = only the N validators with the smallest
        # sha256(pubkey || parent-block-hash) for that checkpoint may
        # vote or carry weight (deterministic set rotation).
        self.committee_size = int(
            getattr(params, "pos_committee_size", 0) or 0)
        # registry
        self.validators: dict[bytes, dict] = {}  # pubkey -> record
        # attestations: (height, blockhash) -> {pubkey: {"weight": int}}
        self.votes: dict[tuple, dict] = {}
        # equivocation evidence: (height, pubkey) -> {blockhash, ...}
        self.seen_hashes: dict[tuple, set] = {}
        # inactivity tracking: pubkey -> last attested checkpoint height
        self.last_attested: dict[bytes, int] = {}
        self.finalized: dict[int, bytes] = {}    # height -> blockhash
        self.slash_events: list = []
        # accounting-stage confiscation: bonded sats of slashed validators.
        # On-chain sweep still requires a consensus bond type (Phase 6d).
        self.confiscated_sats: int = 0
        # reward accounting: actual pool inflow per block height (read
        # from the coinbase pool output — includes the fee share) and
        # per-validator accrued rewards, distributed pro-rata to voters
        # at each finalized checkpoint. Distribution to wallets remains
        # an ops process (pool key) — this is the verifiable ledger.
        self.inflow_by_height: dict[int, int] = {}
        self.rewards: dict[bytes, int] = {}        # pubkey -> sats earned
        # delegator rewards: bond-owner pkh -> sats earned from delegated
        # weight (pro-rata share of the delegate's reward). Claimed via
        # OP_CLAIMD by the owner's own key — no validator registration
        # needed.
        self.delegator_rewards: dict[bytes, int] = {}
        self.claimed_sats: int = 0                 # sats paid out via claims
        self.undistributed_sats: int = 0           # epoch dust/remainder
        self._cur_journal: list | None = None      # set during apply_block
        self.journal: dict[int, list] = {}
        self._load()

    # -- persistence ---------------------------------------------------------
    def _path(self):
        return os.path.join(self.data_dir, "pos.json") if self.data_dir else None

    def _save(self):
        p = self._path()
        if not p:
            return
        try:
            data = {
                "validators": {
                    hash_to_hex(k): {"pkh": v["pkh"].hex(),
                                     "active": v["active"],
                                     "registered": v["registered"],
                                     "slashed": v["slashed"],
                                     "rotated_to": v.get("rotated_to"),
                                     "pq_alg": (v.get("pq") or {}).get("alg"),
                                     "pq_pk": (hash_to_hex(
                                         v["pq"]["pk"])
                                         if v.get("pq") else None),
                                     "bond_pkh": (v.get("bond_pkh").hex()
                                                  if v.get("bond_pkh")
                                                  else None)}
                    for k, v in self.validators.items()},
                "finalized": {str(h): hash_to_hex(bh)
                              for h, bh in self.finalized.items()},
                "slash_events": self.slash_events[-500:],
                "confiscated_sats": self.confiscated_sats,
                "rewards": {hash_to_hex(k): v
                            for k, v in self.rewards.items()},
                "delegator_rewards": {hash_to_hex(k): v
                                      for k, v in
                                      self.delegator_rewards.items()},
                "claimed_sats": self.claimed_sats,
                "undistributed_sats": self.undistributed_sats,
            }
            tmp = p + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, p)
        except OSError:
            pass

    def _load(self):
        p = self._path()
        if not p or not os.path.exists(p):
            return
        try:
            with open(p) as f:
                data = json.load(f)
            # NB: _save writes keys via hash_to_hex (display order =
            # reversed bytes); the inverse is fromhex + [::-1].
            for pk_h, v in data.get("validators", {}).items():
                self.validators[bytes.fromhex(pk_h)[::-1]] = {
                    "pkh": bytes.fromhex(v["pkh"]),
                    "active": bool(v["active"]),
                    "registered": int(v["registered"]),
                    "slashed": bool(v["slashed"]),
                    "rotated_to": v.get("rotated_to"),
                    "bond_pkh": (bytes.fromhex(v["bond_pkh"])
                                 if v.get("bond_pkh") else None),
                    **({"pq": {"alg": v["pq_alg"],
                               "pk": bytes.fromhex(v["pq_pk"])[::-1]}}
                       if v.get("pq_pk") else {})}
            for h, bh in data.get("finalized", {}).items():
                self.finalized[int(h)] = bytes.fromhex(bh)[::-1]
            self.slash_events = data.get("slash_events", [])
            self.confiscated_sats = int(
                data.get("confiscated_sats", 0))
            for pk_h, v in data.get("rewards", {}).items():
                try:
                    self.rewards[bytes.fromhex(pk_h)[::-1]] = int(v)
                except (ValueError, TypeError):
                    pass
            for pk_h, v in data.get("delegator_rewards", {}).items():
                try:
                    self.delegator_rewards[
                        bytes.fromhex(pk_h)[::-1]] = int(v)
                except (ValueError, TypeError):
                    pass
            self.undistributed_sats = int(
                data.get("undistributed_sats", 0))
            self.claimed_sats = int(data.get("claimed_sats", 0))
        except (OSError, ValueError, KeyError):
            pass

    # -- chain hooks -----------------------------------------------------------
    def apply_block(self, block, height: int, lookup_script=None) -> None:
        j = []
        self._cur_journal = j
        try:
            self._apply_block_inner(block, height, j)
        finally:
            self._cur_journal = None
        if j:
            self.journal[height] = j

    def _apply_block_inner(self, block, height: int, j: list) -> None:
        pool_spk = getattr(self.params, "validator_pool_spk", None)
        for tx in block.txs:
            txid = tx.txid()
            # closing a locked stake position reduces the owner's bond
            for vin in tx.vin:
                if vin.is_coinbase():
                    continue
                key = vin.prevout.key()
                pos = self.positions.get(key)
                if pos is not None:
                    del self.positions[key]
                    self.bonded[pos["pkh"]] = \
                        self.bonded.get(pos["pkh"], 0) - pos["amount"]
                    if self.bonded[pos["pkh"]] <= 0:
                        self.bonded.pop(pos["pkh"], None)
                    j.append(("close", key, pos))
            # new registrations / unregistrations
            pp = find_pos_payload(tx)
            if pp is not None:
                op, arg = pp
                if op == OP_REGISTER:
                    try:
                        crypto.parse_pubkey(arg)
                    except ValueError:
                        arg = None
                    if arg is not None:
                        pkh = hash160(arg)
                        prev = self.validators.get(arg)
                        self.validators[arg] = {
                            "pkh": pkh, "active": True,
                            "registered": height, "slashed": False}
                        j.append(("reg", arg, prev))
            # PQ key bindings (OP_REGISTER_PQ): attach an ML-DSA pubkey to
            # an already-registered validator; enables hybrid votes.
            for rp in find_pos_register_pq(tx):
                if rp is None:
                    continue
                rpub, ralg, rpqpk = rp
                v = self.validators.get(rpub)
                if v is not None and not v.get("slashed"):
                    prev_pq = v.get("pq")
                    v["pq"] = {"alg": ralg, "pk": rpqpk}
                    j.append(("regpq", rpub, prev_pq))
            # committed attestations (POSV OP_RETURN) — votes carried
            # inside this block, processed with full add_vote validation
            for raw_vote in find_pos_votes(tx):
                if raw_vote[:1] == bytes([PQ_VOTE_MARKER]):
                    pv = parse_vote_pq(raw_vote)
                    # pq vote: (pub, pq_pk, height, blockhash, sig)
                    vpub, vheight, vbh = (pv[0], pv[2], pv[3]) \
                        if pv is not None else (None, 0, None)
                else:
                    pv = parse_vote(raw_vote)
                    vpub, vheight, vbh = (pv[0], pv[1], pv[2]) \
                        if pv is not None else (None, 0, None)
                if pv is None:
                    continue
                was_final = vheight in self.finalized
                res = self.add_vote(raw_vote)
                if res.get("accepted"):
                    j.append(("cvote", vheight, vbh, vpub))
                    if (not was_final
                            and self.finalized.get(vheight) == vbh):
                        j.append(("cfinal", vheight, vbh))
            # consensus bond positions (POSBOND payload + matching
            # bare-CLTV output0). Regular STK stakes are NOT consensus
            # bonds and can never be slashed.
            bp = find_pos_bond(tx)
            if bp is not None and tx.vout:
                unlock, pkh, delegate = bp
                if delegate is not None:
                    try:
                        crypto.parse_pubkey(delegate)
                    except ValueError:
                        delegate = None    # malformed -> self-bond
                out0 = tx.vout[0]
                if (out0.value > 0
                        and out0.script_pubkey == posbond_spk(unlock)):
                    key = (txid, 0)
                    self.positions[key] = {"pkh": pkh,
                                           "amount": out0.value,
                                           "unlock": unlock,
                                           "delegate": delegate}
                    self.bonded[pkh] = \
                        self.bonded.get(pkh, 0) + out0.value
                    j.append(("open", key))
            # reward claims (OP_CLAIM / OP_CLAIMD): consensus already
            # validated signature/funding/balance in _connect_block —
            # here we only do journaled accounting so reorgs restore
            # balances.
            for c in find_pos_claims(tx):
                if c is None:
                    continue
                pub, amount, _cpkh, _sig, is_del = c
                if is_del:
                    opkh = hash160(pub)
                    if self.delegator_rewards.get(opkh, 0) >= amount:
                        self.delegator_rewards[opkh] -= amount
                        if self.delegator_rewards[opkh] <= 0:
                            self.delegator_rewards.pop(opkh, None)
                        self.claimed_sats += amount
                        j.append(("dclaim", opkh, amount))
                elif self.rewards.get(pub, 0) >= amount:
                    self.rewards[pub] -= amount
                    if self.rewards[pub] <= 0:
                        self.rewards.pop(pub, None)
                    self.claimed_sats += amount
                    j.append(("claim", pub, amount))
            # validator key rotations (OP_ROTATE): old key signs the
            # rotation; rewards + delegated weight follow to the new
            # pubkey (journaled, reorg-safe). See module docstring.
            for r in find_pos_rotates(tx):
                if r is None:
                    continue
                self._apply_rotate(r[0], r[1], r[2], height, j)
        # pool inflow: the coinbase's actual payment to the validator
        # pool script (subsidy share + fee share combined)
        if pool_spk is not None and block.txs:
            pool_in = sum(o.value for o in block.txs[0].vout
                          if o.script_pubkey == pool_spk)
            if pool_in:
                self.inflow_by_height[height] = \
                    self.inflow_by_height.get(height, 0) + pool_in
                j.append(("poolinf", height, pool_in))

        # a reorg may have replaced the block at this height: drop
        # attestation buckets for hashes that are not the new active one
        bh = block.hash()
        for key in [k for k in self.votes if k[0] == height
                    and k[1] != bh]:
            self.votes.pop(key, None)

    def unapply_block(self, entry) -> None:
        "|entry| is a BlockIndexEntry (has .height and .hash)."""
        height = entry.height
        # attestations for the disconnected hash are void
        for key in [k for k in self.votes if k[0] == height]:
            if key[1] == entry.hash:
                self.votes.pop(key, None)
        self.finalized.pop(height, None)
        for op, *rest in reversed(self.journal.pop(height, [])):
            if op == "close":
                key, pos = rest
                self.positions[key] = pos
                self.bonded[pos["pkh"]] = \
                    self.bonded.get(pos["pkh"], 0) + pos["amount"]
            elif op == "open":
                key, = rest
                pos = self.positions.pop(key)
                self.bonded[pos["pkh"]] -= pos["amount"]
                if self.bonded[pos["pkh"]] <= 0:
                    self.bonded.pop(pos["pkh"], None)
            elif op == "reg":
                pub, prev = rest
                if prev is None:
                    self.validators.pop(pub, None)
                else:
                    self.validators[pub] = prev
            elif op == "regpq":
                pub, prev_pq = rest
                v = self.validators.get(pub)
                if v is not None:
                    if prev_pq is None:
                        v.pop("pq", None)
                    else:
                        v["pq"] = prev_pq
            elif op == "cvote":
                # attestation committed in the disconnected block is void
                h, bh, pub = rest
                bucket = self.votes.get((h, bh))
                if bucket is not None and pub in bucket:
                    del bucket[pub]
                    if not bucket:
                        self.votes.pop((h, bh), None)
            elif op == "cfinal":
                h, bh = rest
                if self.finalized.get(h) == bh:
                    self.finalized.pop(h, None)
            elif op == "poolinf":
                h, amt = rest
                self.inflow_by_height[h] = \
                    self.inflow_by_height.get(h, 0) - amt
                if self.inflow_by_height.get(h, 0) <= 0:
                    self.inflow_by_height.pop(h, None)
            elif op == "rwd":
                pub, amt = rest
                self.rewards[pub] = self.rewards.get(pub, 0) - amt
                if self.rewards.get(pub, 0) <= 0:
                    self.rewards.pop(pub, None)
            elif op == "rwdust":
                (amt,) = rest
                self.undistributed_sats -= amt
            elif op == "claim":
                pub, amt = rest
                self.rewards[pub] = self.rewards.get(pub, 0) + amt
                self.claimed_sats -= amt
            elif op == "dclaim":
                pkh, amt = rest
                self.delegator_rewards[pkh] = \
                    self.delegator_rewards.get(pkh, 0) + amt
                self.claimed_sats -= amt
            elif op == "drwd":
                pkh, amt = rest
                self.delegator_rewards[pkh] = \
                    self.delegator_rewards.get(pkh, 0) - amt
                if self.delegator_rewards.get(pkh, 0) <= 0:
                    self.delegator_rewards.pop(pkh, None)
            elif op == "rotate":
                old_pub, new_pub, prev, moved = rest
                self.validators.pop(new_pub, None)
                self.validators[old_pub] = prev
                if moved:
                    self.rewards[new_pub] = \
                        self.rewards.get(new_pub, 0) - moved
                    if self.rewards.get(new_pub, 0) <= 0:
                        self.rewards.pop(new_pub, None)
                    self.rewards[old_pub] = \
                        self.rewards.get(old_pub, 0) + moved
            elif op == "rotdeleg":
                key, old_del = rest
                if key in self.positions:
                    self.positions[key]["delegate"] = old_del
        self._save()

    # -- eligibility ------------------------------------------------------------
    def _eligible_bond(self, pkh: bytes) -> int:
        """Voting weight (sats) of the validator owning `pkh`, counting
        only positions that stay locked beyond the unbonding delay.

        Delegation: a position with `delegate` set counts toward the
        validator whose pubkey it names ( looked up via pkh -> pub );
        positions without delegate count toward the funder's own
        validator identity (pkh match)."""
        tip = self.chain.height
        horizon = tip + self.unbond_delay
        # validator pubkey for this pkh (hash160 is injective in practice)
        vpub = next((p for p, v in self.validators.items()
                     if self._bond_pkh(v) == pkh), None)
        total = 0
        for p in self.positions.values():
            if p["unlock"] <= horizon:
                continue
            d = p.get("delegate")
            if d is not None:
                if vpub is not None and d == vpub:
                    total += p["amount"]
            elif p["pkh"] == pkh:
                total += p["amount"]
        return total

    def _committee(self, height: int):
        """Deterministic committee for checkpoint `height`: the
        `committee_size` eligible validators with the smallest
        sha256(pubkey || hash of block height-1). Returns None when
        committee_size == 0 (every eligible validator counts)."""
        if not self.committee_size:
            return None
        e = self.chain.get_block_index(height - 1) if height > 0 else None
        seed = e.hash if e is not None else b"\x00" * 32
        cands = []
        for pub, v in self.validators.items():
            if (v["active"] and not v["slashed"]
                    and self._eligible_bond(self._bond_pkh(v))
                    >= max(self.min_bond, 1)):
                cands.append((sha256d(pub + seed), pub))
        cands.sort()
        return {pub for _, pub in cands[:self.committee_size]}

    def _validator_for_pubkey(self, pub: bytes, height: int | None = None):
        v = self.validators.get(pub)
        if v is None or not v["active"] or v["slashed"]:
            return None
        if self._eligible_bond(self._bond_pkh(v)) < max(self.min_bond, 1):
            return None
        if height is not None:
            com = self._committee(height)
            if com is not None and pub not in com:
                return None
        return v

    def eligible_bond_total(self, height: int | None = None) -> int:
        com = (self._committee(height)
               if height is not None else None)
        total = 0
        for pub, v in self.validators.items():
            if v["active"] and not v["slashed"]:
                if com is not None and pub not in com:
                    continue
                total += self._eligible_bond(self._bond_pkh(v))
        return total

    def is_slashed_pkh(self, pkh: bytes) -> bool:
        """True if any registered validator owning `pkh` is slashed —
        used by the consensus bond-seizure rule."""
        return any(v["slashed"] and (v["pkh"] == pkh
                                or self._bond_pkh(v) == pkh)
                   for v in self.validators.values())

    def is_slashed_position(self, pos: dict) -> bool:
        """Seizure check for one bond position: slashed if the owner's
        validator identity OR the delegated validator is slashed.
        (Delegated bonds ARE seized — delegators share validator risk.)"""
        if self.is_slashed_pkh(pos["pkh"]):
            return True
        d = pos.get("delegate")
        if d is not None:
            v = self.validators.get(d)
            return bool(v is not None and v["slashed"])
        return False

    def _apply_rotate(self, old_pub: bytes, new_pub: bytes,
                      sig: bytes, height: int, j: list) -> None:
        """Apply one OP_ROTATE payload (already parsed). Lenient like
        registration: malformed/inapplicable rotations are ignored,
        never fatal — the tx itself stays valid."""
        if not self.enabled:
            return
        v = self.validators.get(old_pub)
        if (v is None or not v["active"] or v["slashed"]
                or old_pub == new_pub or new_pub in self.validators
                or not verify_rotate(self.params, old_pub, new_pub, sig)):
            return
        # re-delegate bond positions that pointed at the old key
        for key, pos in self.positions.items():
            if pos.get("delegate") == old_pub:
                pos["delegate"] = new_pub
                j.append(("rotdeleg", key, old_pub))
        # accrued rewards follow the identity
        moved = self.rewards.pop(old_pub, 0)
        if moved:
            self.rewards[new_pub] = self.rewards.get(new_pub, 0) + moved
        prev = dict(v)
        self.validators[old_pub] = {**prev, "active": False,
                                    "rotated_to": hash_to_hex(new_pub)}
        # bond_pkh: the new identity inherits the OLD owner's bond pkh
        # so self-bonded (undelegated) weight follows the rotation —
        # the UTXO pkh can't change, but the validator identity can.
        self.validators[new_pub] = {"pkh": hash160(new_pub),
                                    "bond_pkh": self._bond_pkh(v),
                                    "active": True,
                                    "registered": height,
                                    "slashed": False}
        j.append(("rotate", old_pub, new_pub, prev, moved))

    @staticmethod
    def _bond_pkh(v: dict) -> bytes:
        """Effective bond-owner pkh for weight/seizure lookups —
        normally the validator's own pkh, but a rotated identity
        inherits its predecessor's."""
        return v.get("bond_pkh") or v["pkh"]

    # -- attestations -------------------------------------------------------------
    def add_vote(self, raw: bytes) -> dict:
        """Validate + record an attestation. Returns a result dict."""
        if not self.enabled or not self.interval:
            return {"accepted": False, "reason": "pos disabled"}
        pq_mode = raw[:1] == bytes([PQ_VOTE_MARKER])
        if not pq_mode and getattr(self.params, "pos_require_pq", False):
            return {"accepted": False,
                    "reason": "PQ attestation required on this network"}
        if pq_mode:
            pv = parse_vote_pq(raw)
            if pv is None or not verify_vote_pq(self.params, raw):
                return {"accepted": False,
                        "reason": "malformed/bad PQ vote"}
            pub, pq_pk, height, bh, sig = pv
            v = self.validators.get(pub)
            bound = v is not None and v.get("pq", {}).get("pk") == pq_pk
            if not bound:
                return {"accepted": False,
                        "reason": "PQ key not bound to validator"}
        else:
            p = parse_vote(raw)
            if p is None:
                return {"accepted": False, "reason": "malformed vote"}
            pub, height, bh, sig = p
            if not crypto.ecdsa_verify(
                    vote_digest(self.params, height, bh), sig, pub):
                return {"accepted": False, "reason": "bad signature"}
        if height % self.interval != 0 or height == 0:
            return {"accepted": False, "reason": "not a checkpoint height"}
        tip = self.chain.height
        if height > tip or height <= tip - self.window:
            return {"accepted": False, "reason": "height out of window"}
        e = self.chain.get_block_index(height)
        if e is None or e.hash != bh:
            return {"accepted": False, "reason": "unknown checkpoint block"}
        v = self._validator_for_pubkey(pub, height)
        if v is None:
            return {"accepted": False,
                    "reason": "not an eligible validator"}

        # equivocation: same validator, same height, different hash
        seen_key = (height, pub)
        seen = self.seen_hashes.setdefault(seen_key, set())
        if bh in seen:
            return {"accepted": False, "reason": "duplicate attestation"}
        seen.add(bh)
        if len(seen) > 1:
            self._slash(pub, height, "equivocation",
                        {"attested_hashes": [hash_to_hex(b) for b in seen]})
            return {"accepted": False, "reason": "equivocation — slashed",
                    "slashed": True}

        weight = self._eligible_bond(self._bond_pkh(v))
        bucket = self.votes.setdefault((height, bh), {})
        bucket[pub] = {"weight": weight}
        self.last_attested[pub] = height
        self._check_finality(height, bh)
        return {"accepted": True, "height": height,
                "block": hash_to_hex(bh), "weight": weight}

    def _slash(self, pub: bytes, height: int, reason: str,
               evidence: dict) -> None:
        v = self.validators.get(pub)
        if v is None or v["slashed"]:
            return
        v["slashed"] = True
        # accounting-stage confiscation of the validator's eligible bond.
        # The locked UTXOs themselves stay unspendable-by-consensus until
        # a dedicated slash-bond output type exists (Phase 6d) — this
        # tracks what WOULD be seized so reports/ accounting stay honest.
        conf = self._eligible_bond(self._bond_pkh(v))
        self.confiscated_sats += conf
        self.slash_events.append({
            "pubkey": hash_to_hex(pub), "height": height,
            "reason": reason, "confiscated_sats": conf,
            "evidence": evidence})
        self._save()

    def _bucket_weight(self, height: int, bh: bytes) -> int:
        """Sum of weights of still-eligible validators in this bucket."""
        com = self._committee(height)
        total = 0
        for pub, rec in self.votes.get((height, bh), {}).items():
            v = self.validators.get(pub)
            if (v is not None and v["active"] and not v["slashed"]
                    and self._eligible_bond(self._bond_pkh(v)) > 0
                    and (com is None or pub in com)):
                total += rec["weight"]
        return total

    def _check_finality(self, height: int, bh: bytes) -> None:
        if height in self.finalized:
            return                      # already finalized (any hash)
        total = self.eligible_bond_total(height)
        if total <= 0:
            return
        weight = self._bucket_weight(height, bh)
        if weight * QUORUM_DEN >= total * QUORUM_NUM:
            self.finalized[height] = bh
            self._distribute(height, bh)
            self._save()

    def _bond_split(self, pub: bytes):
        """-> (self_w, [(owner_pkh, amount), ...]) eligible bond split for
        validator `pub` at the current tip.

        self_w   — undelegated positions owned by the validator's own pkh
        delegated— positions (any owner) delegated TO this validator,
                   each carrying its owner pkh for reward attribution.
        Same eligibility rule as _eligible_bond: positions must stay
        locked beyond the unbonding delay."""
        v = self.validators.get(pub)
        if v is None:
            return 0, []
        kp = self._bond_pkh(v)
        horizon = self.chain.height + self.unbond_delay
        self_w = 0
        del_positions = []
        for p in self.positions.values():
            if p["unlock"] <= horizon:
                continue
            d = p.get("delegate")
            if d is not None:
                if d == pub:
                    del_positions.append((p["pkh"], p["amount"]))
            elif p["pkh"] == kp:
                self_w += p["amount"]
        return self_w, del_positions

    def _distribute(self, height: int, bh: bytes) -> None:
        """Distribute the epoch's validator-pool inflow pro-rata to the
        validators who attested the finalized checkpoint.

        Epoch = blocks (prev_finalized_height, height]. Inflow is the
        ACTUAL coinbase pool payments (subsidy + fee shares). Rounding
        dust and any non-voter remainder accrue to undistributed_sats.
        Journaled via _cur_journal when running inside apply_block so
        reorgs undo distributions; gossip-path finality is not journaled
        (same limitation as `finalized` itself).

        Delegator split: the portion of a voter's reward attributable to
        DELEGATED bond weight is shared — `pos_delegator_share_bps` of it
        goes to delegators pro-rata by position amount (into
        delegator_rewards[owner_pkh], claimable via OP_CLAIMD); the rest
        stays with the operator as commission. Self-bonded weight always
        pays the operator in full."""
        prev = max([f for f in self.finalized if f < height] or [0])
        inflow = sum(a for h, a in self.inflow_by_height.items()
                     if prev < h <= height)
        if inflow <= 0:
            return
        bucket = self.votes.get((height, bh), {})
        tot = 0
        for pub, rec in bucket.items():
            v = self.validators.get(pub)
            if v is not None and v["active"] and not v["slashed"]:
                tot += rec["weight"]
        if tot <= 0:
            self.undistributed_sats += inflow
            if self._cur_journal is not None:
                self._cur_journal.append(("rwdust", inflow))
            return
        share_bps = getattr(self.params, "pos_delegator_share_bps", 0)
        dust = inflow
        for pub, rec in bucket.items():
            v = self.validators.get(pub)
            if v is None or not v["active"] or v["slashed"]:
                continue
            amt = inflow * rec["weight"] // tot
            if amt:
                op_amt = amt
                if share_bps:
                    self_w, del_pos = self._bond_split(pub)
                    w = self_w + sum(a for _, a in del_pos)
                    if del_pos and w:
                        del_amt = amt - (amt * self_w // w)
                        deleg_total = del_amt * share_bps // 10000
                        del_sum = sum(a for _, a in del_pos)
                        paid = 0
                        for opkh, oamt in del_pos:
                            s = deleg_total * oamt // del_sum
                            if not s:
                                continue
                            paid += s
                            self.delegator_rewards[opkh] = \
                                self.delegator_rewards.get(opkh, 0) + s
                            if self._cur_journal is not None:
                                self._cur_journal.append(
                                    ("drwd", opkh, s))
                        op_amt = amt - paid
                self.rewards[pub] = self.rewards.get(pub, 0) + op_amt
                dust -= amt          # op_amt + delegator shares = amt
                if self._cur_journal is not None:
                    self._cur_journal.append(("rwd", pub, op_amt))
        if dust:
            self.undistributed_sats += dust
            if self._cur_journal is not None:
                self._cur_journal.append(("rwdust", dust))

    # -- reorg guard ---------------------------------------------------------------
    def is_reorg_safe(self, fork_height: int) -> bool:
        """A reorg to `fork_height` is safe iff it disconnects no finalized
        checkpoint that is on the active chain.

        After a restart the stored chain can be behind a finalized
        checkpoint, or sit on a short fork that does not contain it.
        Those checkpoints are not being disconnected, so catching up to
        the chain that does contain them must stay allowed.
        """
        active = self.chain.active
        for h, bh in self.finalized.items():
            if h >= len(active) or active[h].hash != bh:
                continue
            if h > fork_height:
                return False
        return True

    # -- reporting ------------------------------------------------------------------
    def status(self) -> dict:
        fin = self.finalized
        tip_fin = max(fin) if fin else None
        # inactivity: eligible validators with no attestation in the last
        # 3 checkpoint intervals (reporting only — no slash in v1)
        stale_after = (self.chain.height
                       - 3 * self.interval if self.interval else 0)
        inactive = sum(
            1 for pub, v in self.validators.items()
            if v["active"] and not v["slashed"]
            and self._eligible_bond(self._bond_pkh(v)) >= max(self.min_bond, 1)
            and self.last_attested.get(pub, -1) < stale_after)
        return {
            "enabled": self.enabled,
            "checkpoint_interval": self.interval,
            "min_bond_sats": self.min_bond,
            "unbonding_delay": self.unbond_delay,
            "committee_size": self.committee_size,
            "finality_window": self.window,
            "validators": sum(1 for v in self.validators.values()
                              if v["active"] and not v["slashed"]),
            "inactive_validators": inactive,
            "slashed": sum(1 for v in self.validators.values()
                           if v["slashed"]),
            "confiscated_sats": self.confiscated_sats,
            "pool_inflow_sats": sum(self.inflow_by_height.values()),
            "rewards_total_sats": sum(self.rewards.values()),
            "delegator_rewards_total_sats":
                sum(self.delegator_rewards.values()),
            "delegator_share_bps":
                getattr(self.params, "pos_delegator_share_bps", 0),
            "claimed_sats": self.claimed_sats,
            "undistributed_sats": self.undistributed_sats,
            "total_eligible_bond_sats": self.eligible_bond_total(),
            "quorum_sats": (self.eligible_bond_total() * QUORUM_NUM
                            + QUORUM_DEN - 1) // QUORUM_DEN,
            "finalized_count": len(fin),
            "finalized_tip": (hash_to_hex(fin[tip_fin])
                              if tip_fin is not None else None),
            "finalized_tip_height": tip_fin,
            "chain_height": self.chain.height,
        }

    def votes_for(self, height: int | None = None):
        out = []
        for (h, bh), bucket in sorted(self.votes.items()):
            if height is not None and h != height:
                continue
            for pub, rec in bucket.items():
                out.append({"height": h, "block": hash_to_hex(bh),
                            "pubkey": hash_to_hex(pub),
                            "weight_sats": rec["weight"],
                            "finalized": self.finalized.get(h) == bh})
        return out

    def validators_listing(self):
        out = []
        for pub, v in sorted(self.validators.items(),
                             key=lambda kv: kv[0]):
            out.append({
                "pubkey": hash_to_hex(pub),
                "pkh": v["pkh"].hex(),
                "bond_sats": self.bonded.get(self._bond_pkh(v), 0),
                "bond_alpha": self.bonded.get(self._bond_pkh(v), 0) / 1e8,
                "registered_height": v["registered"],
                "last_attested_height": self.last_attested.get(pub),
                "rewards_sats": self.rewards.get(pub, 0),
                "pq_alg": (v.get("pq") or {}).get("alg"),
                "pq_pk": ((v.get("pq") or {}).get("pk") or b"").hex() or None,
                "active": v["active"],
                "slashed": v["slashed"]})
        return out
