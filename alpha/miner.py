"""Mining: block template construction and the proof-of-work loop.

Mirrors Bitcoin's CreateNewBlock + the miner nonce grind, including the
BIP34 height push in the coinbase, extranonce grinding, segwit witness
commitments (BIP141), and fee collection from mempool transactions.
"""

import os
import struct

from . import constants, script, utils
from .block import Block, BlockHeader, witness_commitment
from .blockchain import Blockchain
from .mempool import Mempool
from .transaction import OutPoint, Transaction, TxIn, TxOut
from .utils import encode_script_num, now


def create_coinbase(height: int, params, payout_script: bytes, fees: int,
                    extra_data: bytes = b"", reserved: bytes | None = None,
                    with_commitment: bytes | None = None,
                    subsidy: int | None = None) -> Transaction:
    """Build the block's coinbase transaction.

    Follows Bitcoin layout: BIP34 height push + arbitrary coinbase data;
    optional segwit reserved-value witness + commitment output.
    `subsidy` overrides the computed subsidy (pass chain.subsidy(height) so
    last_issuance_height truncation is honored).
    """
    script_sig = script.push_data(encode_script_num(height))
    script_sig += script.push_data(extra_data[:96])
    txin = TxIn(
        prevout=OutPoint(constants.COINBASE_PREV_HASH,
                         constants.COINBASE_PREV_VOUT),
        script_sig=script_sig,
        sequence=constants.SEQUENCE_FINAL,
        witness=[reserved] if reserved is not None else [],
    )
    if subsidy is None:
        subsidy = params.initial_subsidy >> (
            min(height // params.halving_interval, constants.MAX_HALVINGS))
    # PoS reward split (alpha/pos.py): when the network defines a validator
    # pool script, the coinbase must carve out the protocol share —
    # pos_subsidy_share_bps of subsidy + pos_fee_share_bps of fees.
    # pool_share() is the same function the consensus check uses.
    from .pos import pool_share, light_share
    from . import minerlock
    pool_spk = getattr(params, "validator_pool_spk", None)
    pool = pool_share(params, subsidy, fees, height)
    # Light-client reward pool: 1% of subsidy to the mobile-app reward
    # wallet (alpha/poolpayout.py splits it daily). Consensus-checked.
    light_spk = getattr(params, "light_pool_spk", None)
    light = light_share(params, subsidy, height)
    # Newly mined reward is time-locked after activation. The validator
    # share below stays on its ordinary script.
    vout = [TxOut(subsidy + fees - pool - light,
                  minerlock.reward_spk(params, height, payout_script))]
    if pool:
        vout.append(TxOut(pool, pool_spk))
    if light:
        vout.append(TxOut(light, light_spk))
    if with_commitment is not None:
        commitment_script = (bytes([script.OP_RETURN, 0x24])
                             + b"\xaa\x21\xa9\xed" + with_commitment)
        vout.append(TxOut(0, commitment_script))
    return Transaction(version=1, vin=[txin], vout=vout, locktime=0)


def create_block_template(chain: Blockchain, mempool: Mempool | None,
                          payout_script: bytes,
                          extra_data: bytes = b"/Alpha/",
                          extranonce: int = 0,
                          reserved: bytes | None = None) -> Block:
    """Assemble a candidate block from the chain tip + mempool."""
    params = chain.params
    tip = chain.tip
    height = tip.height + 1

    # pick mempool transactions by ancestor (CPFP) package feerate,
    # within the weight limit. A low-fee parent with a high-fee child
    # is selected as a package — the package rate is what miners
    # actually compete on (Bitcoin Core behaviour).
    chosen = []
    fees = 0
    weight = 0
    chosen_ids = set()
    if mempool is not None:
        ranked = sorted(mempool.txs,
                        key=lambda t: -mempool.ancestor_feerate(t))
        for txid in ranked:
            if txid in chosen_ids:
                continue
            pkg = [e for e in mempool.package_entries(txid)
                   if e.tx.txid() not in chosen_ids]
            pw = sum(e.tx.weight() for e in pkg)
            if weight + pw > constants.MAX_BLOCK_WEIGHT:
                continue
            for e in pkg:
                chosen.append(e.tx)
                chosen_ids.add(e.tx.txid())
                fees += e.fee
                weight += e.tx.weight()

    need_witness = any(tx.has_witness() for tx in chosen)
    if need_witness and reserved is None:
        reserved = os.urandom(32)

    # extranonce makes each miner's template unique (no duplicate grinding)
    coinbase_data = extra_data + extranonce.to_bytes(4, "little")
    subsidy = chain.subsidy(height)

    # first pass: build coinbase without commitment to compute wtxid root
    coinbase = create_coinbase(height, params, payout_script, fees,
                               coinbase_data, reserved, subsidy=subsidy)
    block_txs = [coinbase] + chosen
    block = Block(txs=block_txs)

    if need_witness:
        commitment = witness_commitment(block, reserved)
        # rebuild coinbase with the commitment output
        coinbase = create_coinbase(height, params, payout_script, fees,
                                   coinbase_data, reserved, commitment,
                                   subsidy=subsidy)
        block.txs[0] = coinbase

    header = BlockHeader(
        version=constants.BLOCK_VERSION,
        prev_hash=tip.hash,
        merkle=b"\x00" * 32,
        timestamp=max(now(), tip.median_time_past() + 1),
        bits=chain.next_work_required(tip),
        nonce=0,
    )
    block.header = header
    block.compute_merkle()
    return block


_HASH_LOCK = __import__("threading").Lock()
_HASH_EVENTS = []  # (timestamp, hashes) recent mining work


def note_hashes(count: int) -> None:
    if count <= 0:
        return
    now = __import__("time").time()
    with _HASH_LOCK:
        _HASH_EVENTS.append((now, int(count)))
        cutoff = now - 120
        while _HASH_EVENTS and _HASH_EVENTS[0][0] < cutoff:
            _HASH_EVENTS.pop(0)


def local_hashps() -> float:
    now = __import__("time").time()
    with _HASH_LOCK:
        cutoff = now - 120
        recent = [(t, n) for t, n in _HASH_EVENTS if t >= cutoff]
    if not recent:
        return 0.0
    span = max(1.0, now - recent[0][0])
    return sum(n for _, n in recent) / span


def mine_block(block: Block, pow_limit_bits: int, max_tries: int | None = None,
               extranonce_start: int = 0) -> bool:
    """Grind the nonce (and the coinbase extranonce on overflow).

    Returns True if a valid proof-of-work was found.
    The serialized 80-byte header is kept in a buffer and only the 4
    nonce bytes are patched per hash — Bitcoin-miner style, ~3-5x faster
    than re-serializing every iteration.
    """
    from .block import pow_digest
    target = block.header.target()
    tb = target.to_bytes(32, "big")          # digest compare, no int alloc
    version = block.header.version
    buf = bytearray(block.header.serialize())          # nonce LE @ offset 76
    # extranonce lives in the last 4 bytes of the coinbase scriptSig
    # (template layout: push(height) + push(extra_data + eno_u32le)).
    # On nonce exhaustion we INCREMENT those 4 bytes in place — the old
    # code appended a new push per cycle, growing scriptSig past the
    # 100-byte consensus limit and producing invalid blocks.
    cb = block.txs[0]
    ss = cb.vin[0].script_sig
    eno_off = len(ss) - 4
    extranonce = (int.from_bytes(ss[eno_off:], "little")
                  + extranonce_start) if eno_off >= 0 else 0
    tries = 0
    while True:
        n = int.from_bytes(buf[76:80], "little") + 1
        while n < 0x100000000:
            buf[76] = n & 0xFF
            buf[77] = (n >> 8) & 0xFF
            buf[78] = (n >> 16) & 0xFF
            buf[79] = (n >> 24) & 0xFF
            tries += 1
            if tries % 20000 == 0:
                note_hashes(20000)
            if pow_digest(bytes(buf), version)[::-1] <= tb:
                note_hashes(tries % 20000)
                block.header.nonce = n
                block._hash = None
                return True
            if max_tries is not None and tries >= max_tries:
                note_hashes(tries % 20000)
                return False
            n += 1
        # nonce exhausted: bump the coinbase extranonce -> new merkle root
        if eno_off < 0:
            return False                     # no extranonce space to grind
        extranonce = (extranonce + 1) & 0xFFFFFFFF
        cb.vin[0].script_sig = (ss[:eno_off]
                                + extranonce.to_bytes(4, "little"))
        block.compute_merkle()
        block._hash = None
        block.header.nonce = 0
        buf = bytearray(block.header.serialize())
