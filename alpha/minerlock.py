"""Six-month lock for newly mined ALPHA.

This module is the only place that defines the miner-lock script and the
activation window. Consensus, mempool, wallet, pool payouts, and coinbase
construction call into it. Setting miner_lock_activation_height back to 0,
or setting miner_lock_end_height, stops new locks without touching the
rest of the chain rules.

Locked outputs use CLTV, so a spend before the unlock height fails script
checks. Block validation and the mempool also reject those spends directly.
The older 100-block coinbase maturity still applies on top of this lock.
Bought coins stay on ordinary scripts and are not locked.

Lock script:
    <unlock_height> OP_CLTV OP_DROP <marker> OP_DROP
    OP_DUP OP_HASH160 <pkh> OP_EQUALVERIFY OP_CHECKSIG

MLOC marks a miner lock that can be spent to ordinary coins after unlock.
MPOL marks a mining-reward custody lock. Spending a custody lock must pay
other keys into MLOC outputs and return change to MPOL. The marker is not
required on the payout transaction. Both markers stay distinct from the
separate staking lock.
"""

from . import script as _script
from .utils import decode_script_num, encode_script_num

MARKER = b"MLOC"
CUSTODY = b"MPOL"
# About 6 months at the 120-second mainnet target: 182.5 days * 720 blocks.
LOCK_BLOCKS = 131_400
PAYOUT_MAGIC = b"MLOC"


def lock_blocks(params) -> int:
    return int(getattr(params, "miner_lock_blocks", LOCK_BLOCKS) or LOCK_BLOCKS)


def active(params, height: int) -> bool:
    """True when newly created mined outputs at `height` must be locked."""
    start = int(getattr(params, "miner_lock_activation_height", 0) or 0)
    if start <= 0 or height < start:
        return False
    end = int(getattr(params, "miner_lock_end_height", 0) or 0)
    if end and height >= end:
        return False
    return True


def unlock_height(created_height: int, params) -> int:
    return int(created_height) + lock_blocks(params)


def _lock_spk(unlock: int, pkh: bytes, marker: bytes) -> bytes:
    if len(pkh) != 20:
        raise ValueError("miner lock needs a 20-byte pubkey hash")
    return (
        _script.push_data(encode_script_num(int(unlock)))
        + bytes([_script.OP_CHECKLOCKTIMEVERIFY, _script.OP_DROP])
        + _script.push_data(marker)
        + bytes([_script.OP_DROP, _script.OP_DUP, _script.OP_HASH160])
        + _script.push_data(pkh)
        + bytes([_script.OP_EQUALVERIFY, _script.OP_CHECKSIG])
    )


def _pq_lock_spk(unlock: int, commit: bytes, marker: bytes) -> bytes:
    if len(commit) != 32:
        raise ValueError("quantum miner lock needs a 32-byte commitment")
    return (
        _script.push_data(encode_script_num(int(unlock)))
        + bytes([_script.OP_CHECKLOCKTIMEVERIFY, _script.OP_DROP])
        + _script.push_data(marker)
        + bytes([_script.OP_DROP])
        + _script.push_data(commit)
    )


def lock_spk(unlock: int, owner: bytes) -> bytes:
    """Miner lock. After this unlock, the owner may pay ordinary coins."""
    if len(owner) == 32:
        return _pq_lock_spk(unlock, owner, MARKER)
    return _lock_spk(unlock, owner, MARKER)


def custody_spk(unlock: int, owner: bytes) -> bytes:
    """Mining-reward custody lock. A spend must keep paying locked outputs."""
    if len(owner) == 32:
        return _pq_lock_spk(unlock, owner, CUSTODY)
    return _lock_spk(unlock, owner, CUSTODY)


def _parse_marked_spk(spk: bytes, markers):
    if not spk:
        return None
    try:
        ops = _script.script_ops(spk)
    except Exception:
        return None
    if (len(ops) < 5
            or ops[0].data is None
            or ops[1].opcode != _script.OP_CHECKLOCKTIMEVERIFY
            or ops[2].opcode != _script.OP_DROP
            or ops[3].data not in markers
            or ops[4].opcode != _script.OP_DROP):
        return None
    owner = None
    if (len(ops) == 10
            and ops[5].opcode == _script.OP_DUP
            and ops[6].opcode == _script.OP_HASH160
            and ops[7].data is not None and len(ops[7].data) == 20
            and ops[8].opcode == _script.OP_EQUALVERIFY
            and ops[9].opcode == _script.OP_CHECKSIG):
        owner = ops[7].data
    elif len(ops) == 6 and ops[5].data is not None and len(ops[5].data) == 32:
        owner = ops[5].data
    if owner is None:
        return None
    try:
        unlock = decode_script_num(ops[0].data)
    except Exception:
        return None
    if unlock <= 0:
        return None
    return unlock, owner, ops[3].data


def parse_quantum_lock(spk: bytes):
    """Return (unlock, commitment) for a quantum miner lock, else None."""
    parsed = _parse_marked_spk(spk, (MARKER, CUSTODY))
    if parsed is None or len(parsed[1]) != 32:
        return None
    return parsed[0], parsed[1]


def parse_lock_spk(spk: bytes):
    """Return (unlock_height, pkh) for a miner or custody lock, else None."""
    parsed = _parse_marked_spk(spk, (MARKER, CUSTODY))
    if parsed is None:
        return None
    return parsed[0], parsed[1]


def is_custody_spk(spk: bytes) -> bool:
    parsed = _parse_marked_spk(spk, (CUSTODY,))
    return parsed is not None


def pkh_from_payout_script(spk: bytes):
    """Pubkey hash for a normal miner payout script, else None."""
    typ, data = _script.solver(spk)
    if typ in (_script.TX_PUBKEYHASH, _script.TX_WITNESS_V0_KEYHASH):
        return data
    return None


def owner_from_payout_script(spk: bytes):
    """Lock owner for a payout script: 20-byte key hash or 32-byte quantum commit."""
    pkh = pkh_from_payout_script(spk)
    if pkh is not None:
        return pkh
    typ, data = _script.solver(spk)
    if typ == _script.TX_WITNESS_UNKNOWN and data and data[0] == 2 and len(data[1]) == 32:
        return data[1]
    return None


def reward_spk(params, height: int, payout_script: bytes) -> bytes:
    """Coinbase payout script: locked after activation, otherwise unchanged."""
    if not active(params, height):
        return payout_script
    owner = owner_from_payout_script(payout_script)
    if owner is None:
        raise ValueError(
            "miner lock requires a P2PKH, P2WPKH, or quantum payout script")
    return custody_spk(unlock_height(height, params), owner)


def locked_spend_error(spk: bytes, spend_height: int):
    """Reject an early spend of a miner-lock output. None means allowed."""
    parsed = parse_lock_spk(spk)
    if parsed is None:
        return None
    unlock, _pkh = parsed
    if spend_height < unlock:
        return "miner lock not expired"
    return None


def check_coinbase(params, height: int, coinbase) -> None:
    """After activation, the miner or pool reward output must be locked.

    The validator-pool output, when present, stays on its ordinary script.
    """
    if not active(params, height):
        return
    if not coinbase.vout:
        raise ValueError("coinbase missing miner reward")
    if not is_custody_spk(coinbase.vout[0].script_pubkey):
        raise ValueError("coinbase miner reward is not locked")
    parsed = parse_lock_spk(coinbase.vout[0].script_pubkey)
    unlock, _pkh = parsed
    if unlock != unlock_height(height, params):
        raise ValueError("coinbase miner lock height is wrong")
    pool_spk = getattr(params, "validator_pool_spk", None)
    if pool_spk and coinbase.vout[0].script_pubkey == pool_spk:
        raise ValueError("validator share cannot be the miner reward")


def payout_payload(unlock: int) -> bytes:
    return PAYOUT_MAGIC + int(unlock).to_bytes(4, "little")


def find_payout_unlock(tx):
    """Unlock height from a pool-payout marker, or None."""
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ != _script.TX_NULL_DATA:
            continue
        ops = _script.script_ops(txo.script_pubkey)
        if len(ops) == 2 and ops[1].data and ops[1].data[:4] == PAYOUT_MAGIC:
            data = ops[1].data
            if len(data) != 8:
                return -1
            return int.from_bytes(data[4:], "little")
    return None


def _spent_scripts(spent_coins):
    scripts = []
    for coin in spent_coins or ():
        if isinstance(coin, (bytes, bytearray)):
            scripts.append(bytes(coin))
        else:
            scripts.append(coin.txout.script_pubkey)
    return scripts


def check_payout(params, height: int, tx, spent_coins=None) -> None:
    """Lock pool payouts, including payouts that omit the lock marker.

    A marked payout must lock every paid output. A spend of a custody
    lock is a mining-reward distribution even without the marker: other
    keys must receive a six-month miner lock, and change must stay in
    custody. After a miner lock expires, that owner may pay ordinary coins.
    """
    unlock = find_payout_unlock(tx)
    custody_pkhs = set()
    for spk in _spent_scripts(spent_coins):
        parsed = _parse_marked_spk(spk, (CUSTODY,))
        if parsed is not None:
            custody_pkhs.add(parsed[1])
    if unlock is None and not custody_pkhs:
        return
    if not active(params, height):
        raise ValueError("miner lock payout before activation")
    min_unlock = unlock_height(height, params)
    if unlock is not None and unlock < min_unlock:
        raise ValueError("pool payout lock is shorter than six months")
    if unlock == -1:
        raise ValueError("pool payout lock marker is malformed")
    paid = 0
    for txo in tx.vout:
        typ, _ = _script.solver(txo.script_pubkey)
        if typ == _script.TX_NULL_DATA:
            continue
        if custody_pkhs:
            parsed = _parse_marked_spk(txo.script_pubkey, (MARKER, CUSTODY))
            if parsed is None or parsed[0] < min_unlock:
                raise ValueError("pool payout output is not locked")
            if unlock is not None and parsed[0] != unlock:
                raise ValueError("pool payout output is not locked")
            out_unlock, out_pkh, marker = parsed
            if out_pkh in custody_pkhs:
                if marker != CUSTODY:
                    raise ValueError("pool payout change is not in custody")
            elif marker != MARKER:
                raise ValueError("pool payout output is not locked")
            paid += 1
            continue
        parsed = _parse_marked_spk(txo.script_pubkey, (MARKER,))
        if parsed is None or parsed[0] != unlock:
            raise ValueError("pool payout output is not locked")
        paid += 1
    if paid == 0:
        raise ValueError("pool payout has no locked outputs")
