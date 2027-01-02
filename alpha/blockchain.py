"""The blockchain: block index, UTXO set, validation, difficulty retargeting,
reorganizations, and the genesis block.

Consensus rules implemented (same as Bitcoin):
  * subsidy: 10 ALPHA halved every 1,051,200 blocks, issuance ends at
    height 10,334,400 (exactly 21M); regtest uses 50 coins / 150-block halvings
  * PoW: sha256d(header) <= target from nBits; retarget every 2016 blocks,
    clamped to [timespan/4, timespan*4]
  * timestamp > median time of previous 11 blocks, < now + 2h
  * coinbase: first tx only, scriptSig 2..100 bytes, BIP34 height push
  * coinbase outputs spendable after 100 confirmations
  * unique txids per block; inputs must exist and not be spent
  * input sum >= output sum (the difference is the miner's fee)
  * every input script must verify (incl. segwit rules + witness commitment)
  * block weight <= 4,000,000; sigops <= 20,000 (weighted)
  * most-work (chainwork) chain selection with reorgs
"""

import os
import struct
import threading
from dataclasses import dataclass

from . import constants, script, utils
from .block import (
    Block, BlockHeader, get_witness_reserved_value, witness_commitment,
)
from .transaction import OutPoint, Transaction, TxIn, TxOut
from .utils import (
    BytesReader, compact_to_target, encode_script_num, hash160, hash_to_hex,
    median, now,
)


class ChainError(Exception):
    """Raised when a block or transaction violates consensus rules."""


# ---------------------------------------------------------------------------
# UTXO / block index records
# ---------------------------------------------------------------------------
@dataclass
class UTXO:
    txout: TxOut
    height: int
    is_coinbase: bool
    mtp: int = 0          # median time past of the creating block (for CSV)


@dataclass(eq=False)  # identity-based: avoids deep recursive __eq__ via parent
class BlockIndexEntry:
    header: BlockHeader
    height: int
    hash: bytes                 # wire order
    chainwork: int
    parent: "BlockIndexEntry | None"

    def median_time_past(self) -> int:
        """Median timestamp of this entry and up to 10 ancestors."""
        times = []
        e = self
        for _ in range(constants.MEDIAN_TIME_SPAN):
            if e is None:
                break
            times.append(e.header.timestamp)
            e = e.parent
        return median(times) if times else 0


# ---------------------------------------------------------------------------
# Genesis block
# ---------------------------------------------------------------------------
# Genesis pays to the uncompressed pubkey of private key 1 (point G). Like
# Bitcoin's genesis coinbase, this output is NOT spendable (kept out of the
# UTXO set), faithfully reproducing the original quirk.
GENESIS_PUBKEY = bytes.fromhex(
    "04"
    "79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
    "483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8")


def make_genesis_block(params) -> Block:
    """Build the genesis block in the exact layout of Bitcoin's genesis."""
    msg = params.genesis_message
    script_sig = (b"\x04" + params.pow_limit_bits.to_bytes(4, "little")
                  + b"\x01\x04" + script.push_data(msg))
    coinbase = Transaction(
        version=1,
        vin=[TxIn(
            prevout=OutPoint(constants.COINBASE_PREV_HASH,
                             constants.COINBASE_PREV_VOUT),
            script_sig=script_sig,
            sequence=constants.SEQUENCE_FINAL)],
        vout=[TxOut(params.initial_subsidy, script.script_p2pk(GENESIS_PUBKEY))],
        locktime=0)
    header = BlockHeader(
        version=1,
        prev_hash=b"\x00" * 32,
        merkle=coinbase.txid(),
        timestamp=params.genesis_timestamp,
        bits=params.pow_limit_bits,
        nonce=0,
    )
    return Block(header, [coinbase])


# ---------------------------------------------------------------------------
# Blockchain
# ---------------------------------------------------------------------------
class Blockchain:
    def __init__(self, params=None, data_dir: str | None = None,
                 autoload: bool = True, verify_workers: int | None = None):
        self.params = params or constants.MAINNET
        self.data_dir = data_dir
        self.lock = threading.RLock()
        # parallel script verification: None -> auto (<=4 workers);
        # 0/1 -> sequential. Perf-only — results are identical either way.
        self.verify_workers = (min(4, os.cpu_count() or 1)
                               if verify_workers is None
                               else verify_workers)

        self.index: dict[bytes, BlockIndexEntry] = {}
        self.blocks: dict[bytes, Block] = {}
        self.active: list[BlockIndexEntry] = []        # active chain by height
        # Hashes already written to blocks.dat. A reorg can activate blocks
        # that arrived earlier as a weaker side branch and were never stored.
        self._stored: set[bytes] = set()
        self.utxo: dict[tuple, UTXO] = {}
        # scriptPubKey -> outpoints. Lets address scans skip the rest of
        # the UTXO set instead of hashing every coin on each wallet load.
        self.utxo_by_spk: dict[bytes, set] = {}
        # height -> (spent-outpoints map, new-issuance delta)
        self.undo: dict[int, tuple] = {}
        # cumulative subsidy issued (incl. genesis); None = unknown
        # (e.g. after assumeutxo snapshot load) -> cap check skipped
        self._issued: int | None = params.initial_subsidy
        # cached UTXO sum; the net UTXO delta of a block equals its
        # issued_delta (coinbase reward minus collected fees), so this
        # stays exact across connects/disconnects. None -> recompute.
        self._supply: int | None = 0
        self.orphans: dict[bytes, list] = {}           # prev_hash -> [Block]
        # orphan flood guard: orphans need NO proof of work (the parent
        # check precedes the PoW check), so without a cap any peer can
        # grow node memory without limit. Bitcoin caps its orphan pool
        # (100 tx / ~20MB); we do the same for blocks.
        self.known_orphan: set = set()                 # hashes currently queued
        self._orphan_bytes = 0
        self.MAX_ORPHANS = 100
        self.MAX_ORPHAN_BYTES = 32 * 1024 * 1024

        # optional index hooks (e.g. the token layer):
        #   on_block_connected(block, entry, lookup_script)
        #   on_block_disconnected(entry)
        self.on_block_connected = None
        self.on_block_disconnected = None
        # prune mode: keep last N block bodies in memory; None = keep all.
        # Persisted in <data_dir>/prune.json and re-applied after _load
        # (blocks.dat replay rebuilds every body, so the setting must be
        # re-enforced on each start). Disk reclaim for old bodies still
        # requires the assumeutxo snapshot flow — documented limitation.
        self.prune_keep: int | None = None
        if data_dir:
            marker = os.path.join(data_dir, "prune.json")
            try:
                if os.path.exists(marker):
                    import json as _json
                    with open(marker) as f:
                        self.prune_keep = int(
                            _json.load(f)["keep_blocks"])
            except Exception:
                self.prune_keep = None
        # optional PoS finality guard: callable(fork_entry) -> bool.
        # Returning False rejects a reorg that would undo a finalized
        # checkpoint (alpha/pos.py wires this on the node).
        self.finality_guard = None
        # optional PosDB reference (alpha/pos.py, wired by the node):
        # enables the consensus bond-seizure rule — spends of tracked
        # POSBOND outputs may only pay the owner, or the validator pool
        # when the owner validator is slashed.
        self.posdb = None

        genesis = make_genesis_block(self.params)
        self._init_chain(genesis)
        if data_dir and autoload:
            self._load()

    def load(self) -> None:
        """(Re)load the stored chain. Call after registering index hooks."""
        if self.data_dir:
            self._load()

    # -- construction --------------------------------------------------------
    def _init_chain(self, genesis: Block) -> None:
        h = genesis.hash()
        entry = BlockIndexEntry(
            header=genesis.header, height=0, hash=h,
            chainwork=utils.work_from_bits(genesis.header.bits), parent=None)
        self.index[h] = entry
        self.blocks[h] = genesis
        self.active = [entry]
        # The genesis coinbase output is intentionally not added to the UTXO
        # set -- same as Bitcoin.

    @property
    def tip(self) -> BlockIndexEntry:
        return self.active[-1]

    @property
    def height(self) -> int:
        return self.tip.height

    def best_block_hash(self) -> bytes:
        return self.tip.hash

    # -- persistence -----------------------------------------------------------
    def _blocks_path(self) -> str:
        return os.path.join(self.data_dir, "blocks.dat")

    def _store_block(self, block: Block) -> None:
        if not self.data_dir:
            return
        os.makedirs(self.data_dir, exist_ok=True)
        with open(self._blocks_path(), "ab") as f:
            payload = block.serialize()
            f.write(struct.pack("<I", len(payload)) + payload)
        self._stored.add(block.hash())

    def _load(self) -> None:
        path = self._blocks_path()
        if not os.path.exists(path):
            return
        with open(path, "rb") as f:
            data = f.read()
        r = BytesReader(data)
        loaded = 0
        print("loading stored chain…", flush=True)
        while not r.eof():
            try:
                size = r.read_u32()
                block = Block.deserialize(r.read(size))
            except Exception:
                break  # corrupt tail (e.g. crashed mid-write) — stop loading
            if block.hash() == self.active[0].hash:
                continue
            self._stored.add(block.hash())
            try:
                self.add_block(block, store=False)
            except ChainError:
                continue  # skip known side-chain / invalid data on load
            loaded += 1
            if loaded % 20000 == 0:
                print(f"loading stored chain… {loaded} blocks, "
                      f"height {self.height}", flush=True)
        print(f"chain loaded at height {self.height}", flush=True)
        if self.prune_keep:
            self.prune(self.prune_keep)

    # -- money supply -----------------------------------------------------------
    def subsidy(self, height: int) -> int:
        if (self.params.last_issuance_height
                and height >= self.params.last_issuance_height):
            return 0
        halvings = height // self.params.halving_interval
        if halvings >= constants.MAX_HALVINGS:
            return 0
        return self.params.initial_subsidy >> halvings

    def total_supply(self) -> int:
        """Sum of all UTXO values — O(1) via incremental tracking
        (falls back to a full scan after an assumeutxo snapshot load)."""
        if self._supply is None:
            with self.lock:
                return sum(utxo.txout.value
                           for utxo in self.utxo.values())
        return self._supply

    # -- difficulty ---------------------------------------------------------------
    def _pow_limit_at(self, height: int) -> int:
        """Effective pow_limit_bits for a block at `height` — permanent
        schedule so blocks mined under a temporary easier limit keep
        validating after the limit is restored."""
        bits = self.params.pow_limit_bits
        for h, b in getattr(self.params, "pow_limit_schedule", ()):
            if h <= height:
                bits = b
        return bits

    def next_work_required(self, prev: BlockIndexEntry) -> int:
        """Bitcoin's GetNextWorkRequired retarget rule."""
        height = prev.height + 1
        limit_bits = self._pow_limit_at(height)
        # one-time planned difficulty resets (e.g. block-time changes):
        # at each configured height the next block's target becomes
        # prev_target * num // den, clamped to the pow_limit in effect
        # at that height (num>den = easier, num<den = harder). Historical
        # resets must stay listed forever so old blocks keep validating.
        for rheight, rnum, rden in getattr(self.params, "pow_resets", ()):
            if rheight == height and rnum > 0 and rden > 0:
                new_target = (compact_to_target(prev.header.bits)
                              * rnum // rden)
                limit = compact_to_target(limit_bits)
                if new_target > limit:
                    new_target = limit
                if new_target < 1:
                    new_target = 1
                return utils.target_to_compact(new_target)
        spacing = self.params.pow_target_spacing
        for below, sp in getattr(self.params, "pow_spacing_schedule", ()):
            if height < below:
                spacing = sp
                break
        interval = self.params.pow_target_timespan // spacing
        if (self.params.pow_no_retargeting
                or height % interval != 0):
            return prev.header.bits

        first = prev
        for _ in range(interval - 1):
            first = first.parent
            if first is None:
                return limit_bits

        target_timespan = self.params.pow_target_timespan
        actual = prev.header.timestamp - first.header.timestamp
        actual = max(target_timespan // 4, min(actual, target_timespan * 4))

        new_target = compact_to_target(prev.header.bits) * actual // target_timespan
        limit = compact_to_target(limit_bits)
        if new_target > limit:
            new_target = limit
        return utils.target_to_compact(new_target)

    def get_block_index(self, height: int) -> BlockIndexEntry | None:
        if 0 <= height < len(self.active):
            return self.active[height]
        return None

    def get_block(self, h: bytes) -> Block | None:
        return self.blocks.get(h)

    def prune(self, keep_blocks: int = 288) -> int:
        """Bitcoin --prune: drop old block bodies, keep headers + UTXO set.

        Keeps the last `keep_blocks` blocks on the active chain. Returns the
        number of bodies pruned.
        """
        cutoff = self.height - keep_blocks
        pruned = 0
        for e in self.active:
            if e.height >= cutoff:
                break
            if self.blocks.pop(e.hash, None) is not None:
                pruned += 1
        return pruned

    def set_prune(self, keep_blocks: int | None) -> int:
        """Enable/disable prune mode and persist it across restarts.

        Returns bodies pruned by the immediate pass (0 when disabling).
        """
        self.prune_keep = keep_blocks
        if self.data_dir:
            import json as _json
            marker = os.path.join(self.data_dir, "prune.json")
            if keep_blocks is None:
                try:
                    os.remove(marker)
                except OSError:
                    pass
            else:
                with open(marker, "w") as f:
                    _json.dump({"keep_blocks": int(keep_blocks)}, f)
        return self.prune(keep_blocks) if keep_blocks else 0

    def prune_height(self) -> int | None:
        """Lowest height whose body is still available, or None if unpruned."""
        if not self.prune_keep:
            return None
        return max(0, self.height - self.prune_keep + 1)

    def is_pruned(self, h: bytes) -> bool:
        """True if `h` is a known block whose body has been pruned."""
        return h in self.index and h not in self.blocks

    # ------------------------------------------------------------------
    # assumeutxo (BIP-proposed fast-sync): dump/load a UTXO snapshot
    # ------------------------------------------------------------------
    def dump_utxo_snapshot(self) -> bytes:
        """Serialize the whole UTXO set + tip hash (like dumptxoutset)."""
        from .utils import ser_compact_size
        with self.lock:
            out = self.tip.hash + ser_compact_size(len(self.utxo))
            for (txid, n), coin in self.utxo.items():
                out += (txid + struct.pack("<I", n)
                        + coin.txout.serialize()
                        + struct.pack("<i", coin.height)
                        + bytes([1 if coin.is_coinbase else 0])
                        + struct.pack("<I", coin.mtp))
        return out

    def load_utxo_snapshot(self, data: bytes):
        """Load a snapshot produced by dump_utxo_snapshot (assumeutxo).

        The snapshot's block hash is trusted as the new tip's ancestor;
        entries after it get connected normally. This mirrors Core's
        assumeutxo+snapshot-load flow.
        """
        from .utils import BytesReader
        r = BytesReader(data)
        base_hash = r.read(32)
        n = r.read_varint()
        from .transaction import TxOut
        utxo = {}
        for _ in range(n):
            txid = r.read(32)
            vout = r.read_u32()
            txo = TxOut.parse(r)
            h = r.read_i32()
            cb = bool(r.read(1)[0])
            mtp = r.read_u32()
            utxo[(txid, vout)] = UTXO(txo, h, cb, mtp)
        self.utxo = utxo
        self._rebuild_utxo_index()
        # cumulative issuance is unknowable from a UTXO snapshot alone
        # (burned coins aren't visible) -> disable the supply-cap check
        self._issued = None
        self._supply = None
        return {"base_blockhash": hash_to_hex(base_hash),
                "coins_loaded": len(utxo)}

    # -- block acceptance ---------------------------------------------------------
    def add_block(self, block: Block, store: bool = True) -> BlockIndexEntry:
        """Validate a block and connect it (possibly triggering a reorg).

        Orphan attachment is iterative: during catch-up a burst of blocks can
        queue thousands of orphans, and a recursive attach would exceed
        Python's recursion limit."""
        with self.lock:
            stack = [block]
            entry = None
            top = True
            while stack:
                b = stack.pop()
                h = b.hash()
                try:
                    if h in self.index:
                        if top:
                            raise ChainError("duplicate block")
                        continue
                    self._check_block(b)
                    e = self._accept_header(b)
                    cp = (self.params.checkpoints or {}).get(e.height)
                    if cp is not None and hash_to_hex(h) != cp:
                        raise ChainError("block conflicts with checkpoint")
                    self.blocks[h] = b
                    fork_height = None
                    if e.chainwork > self.tip.chainwork:
                        fork_height = self._activate(e)
                    # Persist the whole newly active suffix. A reorg connects
                    # side-branch blocks that were indexed earlier and never
                    # written, which left a hole and broke the next reload.
                    if store and fork_height is not None:
                        for entry in self.active[fork_height + 1:]:
                            if entry.hash in self._stored:
                                continue
                            body = self.blocks.get(entry.hash)
                            if body is not None:
                                self._store_block(body)
                    if top:
                        entry = e
                except ChainError:
                    if top:
                        raise
                    continue
                # try to attach orphans that were waiting on this block
                for child in reversed(self.orphans.pop(h, [])):
                    self._forget_orphan(child)
                    stack.append(child)
                top = False
            return entry

    # -- orphan pool bookkeeping ---------------------------------------------
    def _orphan_count(self) -> int:
        return sum(len(v) for v in self.orphans.values())

    def _forget_orphan(self, block: Block) -> None:
        self.known_orphan.discard(block.hash())
        self._orphan_bytes -= block.total_size()

    def _evict_orphan(self) -> None:
        """Drop one queued orphan (oldest bucket, oldest entry)."""
        for prev_hash in list(self.orphans):
            lst = self.orphans.get(prev_hash)
            if not lst:
                self.orphans.pop(prev_hash, None)
                continue
            self._forget_orphan(lst.pop(0))
            if not lst:
                self.orphans.pop(prev_hash, None)
            return

    def _check_block(self, block: Block) -> None:
        """CheckBlock: context-free validity."""
        if not block.txs:
            raise ChainError("block has no transactions")
        if block.weight() > constants.MAX_BLOCK_WEIGHT:
            raise ChainError("block too heavy")
        if not block.check_merkle():
            raise ChainError("bad merkle root")
        if not block.txs[0].is_coinbase():
            raise ChainError("first tx must be coinbase")
        if any(tx.is_coinbase() for tx in block.txs[1:]):
            raise ChainError("multiple coinbase transactions")
        seen = set()
        for tx in block.txs:
            self.check_transaction(tx)
            tid = tx.txid()
            if tid in seen:
                raise ChainError("duplicate txid in block")
            seen.add(tid)

    @staticmethod
    def check_transaction(tx: Transaction) -> None:
        """CheckTransaction: context-free tx validity (same as Bitcoin)."""
        if not tx.vin:
            raise ChainError("tx has no inputs")
        if not tx.vout:
            raise ChainError("tx has no outputs")
        if tx.weight() > constants.MAX_BLOCK_WEIGHT:
            raise ChainError("tx too large")
        total = 0
        for txo in tx.vout:
            if txo.value < 0:
                raise ChainError("negative output value")
            if txo.value > constants.MAX_MONEY:
                raise ChainError("output value too large")
            total += txo.value
            if total > constants.MAX_MONEY:
                raise ChainError("output sum too large")
        if tx.is_coinbase():
            if not (constants.COINBASE_SCRIPT_MIN <= len(tx.vin[0].script_sig)
                    <= constants.COINBASE_SCRIPT_MAX):
                raise ChainError("bad coinbase scriptSig size")
        else:
            for txin in tx.vin:
                if txin.prevout.is_null():
                    raise ChainError("null prevout in non-coinbase input")
            seen = set()
            for txin in tx.vin:
                if txin.prevout.key() in seen:
                    raise ChainError("duplicate input")
                seen.add(txin.prevout.key())

    def _accept_header(self, block: Block) -> BlockIndexEntry:
        """Contextual header checks + index insertion."""
        h = block.hash()
        prev_hash = block.header.prev_hash
        parent = self.index.get(prev_hash)
        if parent is None:
            h = block.hash()
            if h in self.known_orphan:
                raise ChainError("duplicate orphan block")
            # evict oldest orphans until the newcomer fits the caps
            while (self._orphan_count() >= self.MAX_ORPHANS
                   or self._orphan_bytes + block.total_size()
                   > self.MAX_ORPHAN_BYTES):
                self._evict_orphan()
            self.known_orphan.add(h)
            self._orphan_bytes += block.total_size()
            self.orphans.setdefault(prev_hash, []).append(block)
            raise ChainError("orphan block (unknown parent)")

        height = parent.height + 1
        # PoW-v2 mandate first: past the activation height only
        # SHA3-margined blocks are valid. Checked before proof-of-work
        # because the work hash itself depends on version — a v1 header
        # must not be judged under the v2 digest (or the reverse).
        if (self.params.pow_v2_height
                and height >= self.params.pow_v2_height
                and block.header.version < constants.POW_V2_MIN_VERSION):
            raise ChainError("block version too old (PoW v2 required)")

        # PoW: skip check only for the hardcoded genesis (never reaches here)
        if not block.header.check_pow(self._pow_limit_at(height)):
            raise ChainError("insufficient proof of work")

        required_bits = self.next_work_required(parent)
        if block.header.bits != required_bits:
            raise ChainError("incorrect difficulty bits")

        if block.header.timestamp <= parent.median_time_past():
            raise ChainError("timestamp not greater than median time past")
        if block.header.timestamp > now() + constants.MAX_FUTURE_BLOCK_TIME:
            raise ChainError("timestamp too far in the future")

        # tx finality in block context (locktime vs this block's height/time)
        for tx in block.txs[1:]:
            if not tx.is_final(height, block.header.timestamp):
                raise ChainError("non-final transaction in block")

        # BIP34: coinbase must start with a push of the block height
        cb_script = block.txs[0].vin[0].script_sig
        expected_push = script.push_data(encode_script_num(height))
        if not cb_script.startswith(expected_push):
            raise ChainError("coinbase missing block height (BIP34)")

        chainwork = parent.chainwork + utils.work_from_bits(block.header.bits)
        entry = BlockIndexEntry(block.header, height, h, chainwork, parent)
        self.index[h] = entry
        return entry

    @staticmethod
    def _sequence_locks_ok(tx: Transaction, coins: dict, height: int,
                           prev_mtp: int) -> bool:
        """BIP68/BIP112 relative lock-time check for tx inputs."""
        if tx.version < 2:
            return True
        min_height = -1
        min_time = -1
        for key, coin in coins.items():
            seq = next(t.sequence for t in tx.vin if t.prevout.key() == key)
            if seq & constants.SEQUENCE_LOCKTIME_DISABLE_FLAG:
                continue
            masked = seq & constants.SEQUENCE_LOCKTIME_MASK
            # BIP68: the lock is (distance - 1). Sequence 0 is spendable
            # in the same block; sequence N is spendable N blocks later.
            if seq & constants.SEQUENCE_LOCKTIME_TYPE_FLAG:
                t = (coin.mtp
                     + (masked << constants.SEQUENCE_LOCKTIME_GRANULARITY)
                     - 1)
                min_time = max(min_time, t)
            else:
                min_height = max(min_height, coin.height + masked - 1)
        if min_height >= height:
            return False
        if min_time >= prev_mtp:
            return False
        return True

    # -- chain activation / reorgs -------------------------------------------------
    def _find_fork(self, entry: BlockIndexEntry) -> BlockIndexEntry:
        e = entry
        while e is not None and (e.height >= len(self.active)
                                 or self.active[e.height].hash != e.hash):
            e = e.parent
        return e

    def _activate(self, new_tip: BlockIndexEntry) -> int:
        fork = self._find_fork(new_tip)
        if fork is None:
            raise ChainError("cannot reorganize before genesis")
        cps = self.params.checkpoints or {}
        last_cp = max(cps) if cps else -1
        if fork.height < last_cp <= self.tip.height:
            raise ChainError("reorg would undo a checkpointed block")
        # The finality guard only matters when the activation would
        # actually disconnect blocks (fork below the current tip).
        # A pure tip-extension (fork IS the tip — e.g. every block during
        # _load replay) disconnects nothing, so the guard must not fire:
        # otherwise a node with finalized checkpoints could never reload.
        if (self.finality_guard is not None
                and fork is not self.tip
                and not self.finality_guard(fork)):
            raise ChainError(
                "reorg would undo a finalized checkpoint")
        # collect blocks to connect (from fork's child to new_tip)
        to_connect = []
        e = new_tip
        while e is not fork:
            to_connect.append(e)
            e = e.parent
        to_connect.reverse()

        # disconnect back to the fork
        while self.tip is not fork:
            self._disconnect(self.tip)
        # connect the new branch
        for e in to_connect:
            self._connect(e)
        return fork.height

    def _connect(self, entry: BlockIndexEntry) -> None:
        block = self.blocks[entry.hash]
        spent, issued_delta = self._connect_block(block, entry)
        self.undo[entry.height] = (spent, issued_delta)
        while len(self.active) > entry.height:
            self.active.pop()
        self.active.append(entry)

    def _disconnect(self, entry: BlockIndexEntry) -> None:
        block = self.blocks[entry.hash]
        self._disconnect_block(block, entry)
        self.active.pop()

    def _connect_block(self, block: Block, entry: BlockIndexEntry) -> dict:
        """Full consensus validation + UTXO update. Returns spent-outpoint map."""
        height = entry.height
        spent: dict = {}
        fees = 0
        total_sigops_weight = 0

        mtp = entry.median_time_past()
        flags = script.STANDARD_SCRIPT_FLAGS

        prev_mtp = entry.parent.median_time_past() if entry.parent else 0

        # txid -> (position, tx) for O(1) intra-block output lookups
        # (was O(txs) scan per input -> O(n^2) on dense blocks)
        txmap = {t.txid(): (i, t) for i, t in enumerate(block.txs)}

        # -- per-transaction validation --------------------------------------
        # Phase 1 (sequential): resolve every input — order-sensitive
        # checks (double-spend, maturity, sums) stay in tx order.
        resolved = []
        for tx_i, tx in enumerate(block.txs):
            if tx.is_coinbase():
                continue

            tx_in_sum = 0
            view = {}
            bond_pkhs = set()
            bond_recs = []
            # pass 1: resolve ALL input coins (BIP341 sighash needs every
            # prevout's amount + scriptPubKey before any script runs)
            for txin in tx.vin:
                key = txin.prevout.key()
                coin = self.utxo.get(key) or view.get(key)
                if coin is None:
                    # outputs created earlier in this same block are spendable
                    coin = self._utxo_from_txmap(
                        txmap, tx_i, key, height, mtp)
                if coin is None:
                    raise ChainError("input spent or missing")
                if self.posdb is not None:
                    pos = self.posdb.positions.get(key)
                    if pos is not None:
                        bond_pkhs.add(pos["pkh"])
                        bond_recs.append(pos)
                if coin.is_coinbase and (height - coin.height
                                         < self.params.coinbase_maturity):
                    raise ChainError("immature coinbase spend")
                from . import minerlock
                lock_err = minerlock.locked_spend_error(
                    coin.txout.script_pubkey, height)
                if lock_err:
                    raise ChainError(lock_err)
                # `spent` is populated during THIS phase (below), so the
                # membership test sees every outpoint already consumed by
                # an earlier tx in this block — the previous code only
                # filled `spent` in phase 3, making this check dead and
                # letting double-spends reach the UTXO-apply phase, which
                # raised mid-mutation and corrupted the UTXO set.
                if key in spent:
                    raise ChainError("double spend in block")
                tx_in_sum += coin.txout.value
                view[key] = coin
                spent[key] = coin
                if tx_in_sum > constants.MAX_MONEY:
                    raise ChainError("input sum too large")

            prevouts = {
                "amounts": [view[t.prevout.key()].txout.value for t in tx.vin],
                "spks": [view[t.prevout.key()].txout.script_pubkey
                         for t in tx.vin],
            }
            resolved.append((tx_i, tx, view, prevouts, tx_in_sum,
                             bond_pkhs, bond_recs))

        # Phase 2: script verification — independent per input, so it
        # runs on a worker pool when profitable (deterministic: errors
        # are re-raised in job order, identical to sequential).
        self._verify_block_scripts(resolved, height, prev_mtp, flags)

        # Phase 3 (sequential): sigops, sequence locks, bond-seizure,
        # reward claims, fees — deterministic per-tx accounting.
        claim_spent: dict = {}   # pubkey -> sats claimed this block
        for (tx_i, tx, view, prevouts, tx_in_sum,
             bond_pkhs, bond_recs) in resolved:
            for n_in, txin in enumerate(tx.vin):
                coin = view[txin.prevout.key()]
                # sigops: p2sh redeem + witness program (weighted BIP141)
                total_sigops_weight += 4 * script.count_p2sh_sigops(
                    txin.script_sig, coin.txout.script_pubkey)
                total_sigops_weight += script.count_witness_sigops(
                    coin.txout.script_pubkey, txin.script_sig, txin.witness)

            if not self._sequence_locks_ok(tx, view, height, prev_mtp):
                raise ChainError("sequence locks not satisfied")

            # PoS bond-seizure rule: a spend of a tracked POSBOND output
            # may only pay the bond owner's own scripts — or the validator
            # pool when the owner is slashed (confiscation). The bare-CLTV
            # bond script needs no signature, so without this rule a
            # slashed (or even mature) bond could be stolen by anyone.
            if bond_pkhs:
                if len(bond_pkhs) > 1:
                    raise ChainError("mixed bond spends in one tx")
                pkh = next(iter(bond_pkhs))
                allowed = {script.script_p2pkh(pkh),
                           script.script_p2wpkh(pkh)}
                pool = getattr(self.params, "validator_pool_spk", None)
                if (pool is not None and self.posdb is not None
                        and any(self.posdb.is_slashed_position(p)
                                for p in bond_recs)):
                    allowed.add(pool)
                for o in tx.vout:
                    if o.script_pubkey not in allowed:
                        raise ChainError(
                            "bond spend must pay owner or pool")

            # PoS reward claims (OP_CLAIM): must be pool-funded, signed
            # by the validator, within accrued rewards, and pay the
            # signed claimant script. See alpha/pos.py for the wire
            # format and the honest trust limitation.
            if self.posdb is not None:
                from . import pos as _pos
                claims = _pos.find_pos_claims(tx)
                if claims:
                    self._check_pos_claims(tx, claims, view,
                                           claim_spent)

            if tx_in_sum < tx.total_output_value():
                raise ChainError("inputs less than outputs")
            fee = tx_in_sum - tx.total_output_value()
            if fee < 0 or fee > constants.MAX_MONEY:
                raise ChainError("bad fee")
            fees += fee

            base_sig = sum(script.get_sig_op_count(o.script_pubkey)
                           for o in tx.vout) + \
                sum(script.get_sig_op_count(i.script_sig) for i in tx.vin)
            total_sigops_weight += base_sig * 4

        if total_sigops_weight > constants.MAX_BLOCK_SIGOPS_COST:
            raise ChainError("too many sigops")

        # -- segwit witness commitment (BIP141) --------------------------------
        self._check_witness_commitment(block)

        # -- block reward ------------------------------------------------------
        subsidy = self.subsidy(height)
        reward = block.txs[0].total_output_value()
        if reward > subsidy + fees:
            raise ChainError("coinbase pays too much")
        # PoS reward split: when the network defines a validator pool
        # script, the coinbase must pay at least the protocol share of
        # subsidy + fees to it (alpha/pos.py accounting).
        pool_spk = getattr(self.params, "validator_pool_spk", None)
        if pool_spk is not None:
            from .pos import pool_share
            pool_need = pool_share(self.params, subsidy, fees, height)
            pool_paid = sum(o.value for o in block.txs[0].vout
                            if o.script_pubkey == pool_spk)
            if pool_paid < pool_need:
                raise ChainError("coinbase missing validator pool share")
        # Light-client reward pool: coinbase must also pay the 1% subsidy
        # share once light_pool_activation_height is reached.
        light_spk = getattr(self.params, "light_pool_spk", None)
        if light_spk is not None:
            from .pos import light_share
            light_need = light_share(self.params, subsidy, height)
            light_paid = sum(o.value for o in block.txs[0].vout
                             if o.script_pubkey == light_spk)
            if light_paid < light_need:
                raise ChainError("coinbase missing light pool share")
        from . import minerlock
        try:
            minerlock.check_coinbase(self.params, height, block.txs[0])
        except ValueError as e:
            raise ChainError(str(e))
        for _tx_i, tx, view, _prevouts, _tx_in_sum, _bond_pkhs, _bond_recs in resolved:
            spent_coins = [view[txin.prevout.key()] for txin in tx.vin]
            try:
                minerlock.check_payout(self.params, height, tx, spent_coins)
            except ValueError as e:
                raise ChainError(str(e))

        # -- index hook (token layer etc.): runs while spent coins still exist
        if self.on_block_connected is not None:
            self.on_block_connected(block, entry,
                                    self.utxo_script_lookup(block),
                                    self.utxo_txout_lookup(block))

        # -- exact supply cap: cumulative new issuance may never exceed 21M --
        # Checked BEFORE the UTXO set is touched. Raising after the loop
        # used to leave a rejected block's outputs in the set.
        issued_delta = reward - fees          # subsidy actually paid (<= subsidy)
        if (self._issued is not None
                and self._issued + issued_delta > constants.MAX_MONEY):
            raise ChainError("supply cap exceeded")

        # -- apply to UTXO set --------------------------------------------------
        # `applied_spent` must contain ONLY coins that existed before this
        # block. Outputs created earlier in the same block are removed by the
        # "remove outputs" step on disconnect; recording them here would
        # resurrect them as phantom UTXOs after a reorg.
        applied_spent = {}
        block_txids = set()
        for tx_i, tx in enumerate(block.txs):
            if not tx.is_coinbase():
                for txin in tx.vin:
                    key = txin.prevout.key()
                    coin = self.utxo.pop(key, None)
                    if coin is not None:
                        self._utxo_index_del(key, coin)
                    if coin is None:
                        # spent an output created earlier in this block
                        coin = self._utxo_from_txmap(
                            txmap, tx_i, key, height, mtp)
                    if coin is None:
                        raise ChainError("internal: missing spend")
                    if key[0] not in block_txids:
                        applied_spent[key] = coin
            tid = tx.txid()
            block_txids.add(tid)
            for n, txo in enumerate(tx.vout):
                coin = UTXO(txo, height, tx.is_coinbase(), mtp)
                self.utxo[(tid, n)] = coin
                self._utxo_index_add((tid, n), coin)

        if self._issued is not None:
            self._issued += issued_delta
        if self._supply is not None:
            self._supply += issued_delta
        return applied_spent, issued_delta

    def _check_pos_claims(self, tx: Transaction, claims: list,
                          view: dict, claim_spent: dict) -> None:
        """Enforce POSR reward-claim rules (see alpha/pos.py).

        `claims` entries are parse_claim() results — (pub, amount,
        pkh, sig) or None for malformed payloads."""
        from . import pos as _pos
        pool_spk = getattr(self.params, "validator_pool_spk", None)
        if pool_spk is None or self.posdb is None \
                or not getattr(self.posdb, "enabled", False):
            raise ChainError("reward claims require an enabled PoS pool")
        # funding: at least one input must be a validator-pool UTXO —
        # claims redistribute pool funds, they can never mint new coins
        if not any(view[i.prevout.key()].txout.script_pubkey == pool_spk
                   for i in tx.vin):
            raise ChainError("reward claim not funded by validator pool")
        for c in claims:
            if c is None:
                raise ChainError("malformed reward claim")
            pub, amount, pkh, sig, is_del = c
            if is_del:
                # delegator claim (OP_CLAIMD): owner key signs; rewards
                # are keyed by owner pkh = hash160(pub). The delegator
                # need not be a registered validator.
                if not _pos.verify_claimd(self.params, pub, amount,
                                          pkh, sig):
                    raise ChainError("bad delegator claim signature")
                opkh = hash160(pub)
                avail = (self.posdb.delegator_rewards.get(opkh, 0)
                         - claim_spent.get(("d", opkh), 0))
                if amount > avail:
                    raise ChainError("claim exceeds accrued rewards")
                dests = {script.script_p2pkh(pkh),
                         script.script_p2wpkh(pkh)}
                if not any(o.script_pubkey in dests and o.value >= amount
                           for o in tx.vout):
                    raise ChainError("claim does not pay claimant")
                claim_spent[("d", opkh)] = \
                    claim_spent.get(("d", opkh), 0) + amount
                continue
            if not _pos.verify_claim(self.params, pub, amount, pkh, sig):
                raise ChainError("bad reward claim signature")
            v = self.posdb.validators.get(pub)
            if v is None or v["slashed"]:
                raise ChainError("claim by unknown or slashed validator")
            avail = (self.posdb.rewards.get(pub, 0)
                     - claim_spent.get(("v", pub), 0))
            if amount > avail:
                raise ChainError("claim exceeds accrued rewards")
            dests = {script.script_p2pkh(pkh), script.script_p2wpkh(pkh)}
            if not any(o.script_pubkey in dests and o.value >= amount
                       for o in tx.vout):
                raise ChainError("claim does not pay claimant")
            claim_spent[("v", pub)] = claim_spent.get(("v", pub), 0) + amount

    def _verify_block_scripts(self, resolved: list, height: int,
                              prev_mtp: int, flags: int) -> None:
        """Verify every resolved input script.

        Input scripts are independent given prevouts, so verification
        parallelizes cleanly. Errors are re-raised in job order — the
        first failure is identical to the sequential result, keeping
        consensus behavior deterministic."""
        jobs = []
        for (_tx_i, tx, view, prevouts, _sum, _bp, _br) in resolved:
            for n_in, txin in enumerate(tx.vin):
                coin = view[txin.prevout.key()]
                jobs.append((tx, txin, coin, n_in, prevouts))

        def run(job):
            tx, txin, coin, n_in, prevouts = job
            try:
                script.verify_script(
                    txin.script_sig, coin.txout.script_pubkey, tx,
                    n_in, coin.txout.value, flags,
                    block_height=height, block_time=prev_mtp,
                    all_prevouts=prevouts)
                return None
            except Exception as e:                      # noqa: BLE001
                return e

        workers = self.verify_workers
        if workers <= 1 or len(jobs) < 8:
            errs = [run(j) for j in jobs]
        else:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=workers) as ex:
                errs = list(ex.map(run, jobs))
        for e in errs:
            if e is None:
                continue
            if isinstance(e, script.ScriptError):
                raise ChainError(f"script verification failed: {e}")
            raise e

    @staticmethod
    def _utxo_from_txmap(txmap: dict, before_tx: int, key,
                         height: int, mtp: int = 0) -> UTXO | None:
        """Look up an output created by an earlier tx in the same block."""
        hit = txmap.get(key[0])
        if hit is None or hit[0] >= before_tx or key[1] >= len(hit[1].vout):
            return None
        tx = hit[1]
        return UTXO(tx.vout[key[1]], height, tx.is_coinbase(), mtp)

    def _check_witness_commitment(self, block: Block) -> None:
        has_witness = block.has_witness()
        commitment = None
        # BIP141: if several commitments exist, the highest output index
        # is the one that counts. reversed() + break selects that one.
        for txo in reversed(block.txs[0].vout):
            spk = txo.script_pubkey
            # OP_RETURN PUSH36( aa21a9ed || 32-byte commitment )
            if (len(spk) == 38 and spk[0] == script.OP_RETURN
                    and spk[1] == 0x24 and spk[2:6] == b"\xaa\x21\xa9\xed"):
                commitment = spk[6:]
                break
        reserved = get_witness_reserved_value(block)
        if has_witness:
            if commitment is None or reserved is None:
                raise ChainError("missing witness commitment")
            if witness_commitment(block, reserved) != commitment:
                raise ChainError("bad witness commitment")
        else:
            if commitment is not None and reserved is None:
                raise ChainError("unexpected witness commitment")

    def _disconnect_block(self, block: Block, entry: BlockIndexEntry) -> None:
        if self.on_block_disconnected is not None:
            self.on_block_disconnected(entry)
        height = entry.height
        spent, issued_delta = self.undo.pop(height, ({}, 0))
        if self._issued is not None:
            self._issued -= issued_delta
        if self._supply is not None:
            self._supply -= issued_delta
        # remove outputs created by this block (reverse tx order)
        for tx in reversed(block.txs):
            tid = tx.txid()
            for n in range(len(tx.vout)):
                key = (tid, n)
                coin = self.utxo.pop(key, None)
                if coin is not None:
                    self._utxo_index_del(key, coin)
        # restore spent outputs
        for key, coin in spent.items():
            self.utxo[key] = coin
            self._utxo_index_add(key, coin)

    # -- helpers -------------------------------------------------------------
    def _utxo_index_add(self, key: tuple, coin: UTXO) -> None:
        spk = coin.txout.script_pubkey
        bucket = self.utxo_by_spk.get(spk)
        if bucket is None:
            bucket = set()
            self.utxo_by_spk[spk] = bucket
        bucket.add(key)

    def _utxo_index_del(self, key: tuple, coin: UTXO) -> None:
        spk = coin.txout.script_pubkey
        bucket = self.utxo_by_spk.get(spk)
        if not bucket:
            return
        bucket.discard(key)
        if not bucket:
            del self.utxo_by_spk[spk]

    def _rebuild_utxo_index(self) -> None:
        self.utxo_by_spk = {}
        for key, coin in self.utxo.items():
            self._utxo_index_add(key, coin)

    def utxos_for_scripts(self, scripts) -> list:
        """Return [(outpoint, UTXO), ...] for the given scriptPubKeys."""
        if self.utxo and not self.utxo_by_spk:
            self._rebuild_utxo_index()
        out = []
        seen = set()
        for spk in scripts:
            for key in self.utxo_by_spk.get(spk, ()):
                if key in seen:
                    continue
                coin = self.utxo.get(key)
                if coin is None:
                    continue
                seen.add(key)
                out.append((key, coin))
        return out

    def get_utxo(self, txid: bytes, n: int) -> UTXO | None:
        return self.utxo.get((txid, n))

    def utxo_script_lookup(self, block: Block | None = None):
        """Return a lookup(prevout_key) -> script_pubkey for block indexing.

        Resolves inputs against the current UTXO set plus outputs created
        earlier inside `block` (for intra-block chains).
        """
        def lookup(key) -> bytes | None:
            coin = self.utxo.get(key)
            if coin is not None:
                return coin.txout.script_pubkey
            if block is not None:
                for tx in block.txs:
                    if tx.txid() == key[0] and key[1] < len(tx.vout):
                        return tx.vout[key[1]].script_pubkey
            return None
        return lookup

    def utxo_txout_lookup(self, block: Block | None = None):
        """Return a lookup(prevout_key) -> TxOut for block indexing.

        Same resolution as utxo_script_lookup but returns the full
        TxOut (value + script_pubkey) so spend-side indexes can record
        the spent amount, not just the sender address.
        """
        def lookup(key):
            coin = self.utxo.get(key)
            if coin is not None:
                return coin.txout
            if block is not None:
                for tx in block.txs:
                    if tx.txid() == key[0] and key[1] < len(tx.vout):
                        return tx.vout[key[1]]
            return None
        return lookup

    def block_locator(self) -> list:
        """Bitcoin getheaders locator: tip back with exponentially wider steps."""
        hashes = []
        step = 1
        i = len(self.active) - 1
        while i >= 0:
            hashes.append(self.active[i].hash)
            if len(hashes) >= 10:
                step *= 2
            i -= step
            if i < 0 and len(hashes) and hashes[-1] != self.active[0].hash:
                hashes.append(self.active[0].hash)
        return hashes
