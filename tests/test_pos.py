"""PoS finality layer tests (alpha/pos.py).

Covers: registration + bond accounting, attestation validation,
stake-weighted 2/3 quorum finality, the reorg finality guard,
equivocation slashing, and chain replay/undo integrity.
"""

import unittest
from dataclasses import replace

from alpha import constants, crypto, miner, pos, script, staking as _stk, \
    utils
from alpha.block import Block, BlockHeader
from alpha.blockchain import Blockchain, ChainError
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import WalletKey

BOND = 100_000_000          # 1 ALPHA
FEE = 2000


def fresh_chain():
    return Blockchain(constants.REGTEST)


def sign_tx(prev_txid, vout, outputs, sign_key):
    """P2PKH spend -> arbitrary outputs, signed by sign_key."""
    tx = Transaction(version=2)
    tx.vin = [TxIn(OutPoint(prev_txid, vout), sequence=0xFFFFFFFD)]
    tx.vout = [TxOut(v, spk) for spk, v in outputs]
    sh = tx.signature_hash(sign_key.script_p2pkh, 0, 1)
    sig = crypto.ecdsa_sign_der(sh, sign_key.priv) + b"\x01"
    tx.vin[0].script_sig = script.push_data(sig) + script.push_data(
        sign_key.pubkey)
    return tx


def mine_block(chain, key):
    b = miner.create_block_template(chain, None, key.script_p2pkh)
    assert miner.mine_block(b, chain.params.pow_limit_bits)
    chain.add_block(b)
    return b


_SIDE_TAG = [0]


def mine_on(chain, entry, key):
    """Mine a block on an arbitrary index entry (side-branch capable).
    Each call gets a unique extranonce tag so same-height side blocks
    never collide with the active block's hash."""
    _SIDE_TAG[0] += 1
    height = entry.height + 1
    cb = miner.create_coinbase(
        height, chain.params, key.script_p2pkh, 0,
        extra_data=b"/Alpha/" + _SIDE_TAG[0].to_bytes(4, "little"),
        subsidy=chain.subsidy(height))
    blk = Block(txs=[cb])
    blk.header = BlockHeader(
        version=constants.BLOCK_VERSION, prev_hash=entry.hash,
        merkle=b"\x00" * 32,
        timestamp=max(utils.now(), entry.median_time_past() + 1),
        bits=chain.next_work_required(entry), nonce=0)
    blk.compute_merkle()
    assert miner.mine_block(blk, chain.params.pow_limit_bits)
    chain.add_block(blk)
    return blk


def mature_coinbases(chain):
    return [(k, c) for k, c in chain.utxo.items()
            if c.is_coinbase and chain.height - c.height >= 100]


class PosFixture(unittest.TestCase):
    """Regtest chain at height 102: val bonded (1 ALPHA) + registered."""

    val = WalletKey(22)

    def setUp(self):
        self.chain = fresh_chain()
        self.pos = pos.PosDB(constants.REGTEST, self.chain)
        self.chain.on_block_connected = (
            lambda b, e, lookup: self.pos.apply_block(b, e.height, lookup))
        self.chain.on_block_disconnected = (
            lambda e: self.pos.unapply_block(e))
        self.chain.finality_guard = (
            lambda fork: self.pos.is_reorg_safe(fork.height))
        self.funder = WalletKey(11)
        for _ in range(105):
            mine_block(self.chain, self.funder)
        self._add_validator(self.val)          # -> height 106

    def _add_validator(self, key):
        """Bond `key` with BOND sats (stake 5000 blocks) + register pubkey.
        One tx carries the STK stake payload and the POS register payload."""
        chain = self.chain
        coins = mature_coinbases(chain)
        assert coins, "need a mature coinbase"
        (coin_key, coin), = coins[:1]
        unlock = chain.height + 5000
        pkh = key.pubkey_hash
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        tx = sign_tx(coin_key[0], coin_key[1], [
            (_stk.stake_spk(unlock, pkh), BOND),
            (script.script_op_return(_stk.encode_stake(unlock, pkh)), 0),
            (script.script_op_return(pos.encode_register(pub)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - BOND - FEE),
        ], self.funder)
        b = miner.create_block_template(chain, None, self.funder.script_p2pkh)
        b.txs.append(tx)
        b.compute_merkle()
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)

    def _vote(self, key, height, block_hash):
        return pos.make_vote(key.priv, self.chain.params, height, block_hash)


class TestRegistration(PosFixture):
    def test_validator_registered_and_bonded(self):
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        v = self.pos.validators.get(pub)
        self.assertIsNotNone(v)
        self.assertTrue(v["active"])
        self.assertFalse(v["slashed"])
        self.assertEqual(self.pos.bonded[self.val.pubkey_hash], BOND)

    def test_bond_position_tracked(self):
        self.assertEqual(len(self.pos.positions), 1)
        rec = next(iter(self.pos.positions.values()))
        self.assertEqual(rec["amount"], BOND)
        self.assertEqual(rec["pkh"], self.val.pubkey_hash)


class TestAttestations(PosFixture):
    def test_vote_roundtrip_and_verify(self):
        e = self.chain.tip
        raw = self._vote(self.val, e.height, e.hash)
        self.assertTrue(pos.verify_vote(self.chain.params, raw))
        # different network magic -> different digest -> invalid
        self.assertFalse(pos.verify_vote(constants.TESTNET, raw))

    def test_checkpoint_height_required(self):
        e = self.chain.get_block_index(102)      # 102 % 10 != 0
        res = self.pos.add_vote(self._vote(self.val, 102, e.hash))
        self.assertFalse(res["accepted"])
        self.assertIn("checkpoint", res["reason"])

    def test_unregistered_validator_rejected(self):
        other = WalletKey(99)
        e = self.chain.get_block_index(100)
        res = self.pos.add_vote(self._vote(other, 100, e.hash))
        self.assertFalse(res["accepted"])

    def test_bad_signature_rejected(self):
        e = self.chain.get_block_index(100)
        raw = bytearray(self._vote(self.val, 100, e.hash))
        raw[-1] ^= 0xFF
        res = self.pos.add_vote(bytes(raw))
        self.assertFalse(res["accepted"])

    def test_finality_single_validator(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        res = self.pos.add_vote(self._vote(self.val, 110, cp.hash))
        self.assertTrue(res["accepted"])
        self.assertEqual(self.pos.finalized.get(110), cp.hash)
        self.assertTrue(self.pos.is_reorg_safe(110))
        self.assertFalse(self.pos.is_reorg_safe(109))


    def test_unbonding_delay_excludes_short_lock(self):
        """Stake exitable within pos_unbonding_delay blocks earns no
        voting weight — prevents bond-then-instant-exit."""
        chain = self.chain
        key = WalletKey(44)
        (ck, coin), = mature_coinbases(chain)[:1]
        unlock = chain.height + self.pos.unbond_delay   # == horizon: excluded
        pkh = key.pubkey_hash
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        tx = sign_tx(ck[0], ck[1], [
            (_stk.stake_spk(unlock, pkh), BOND),
            (script.script_op_return(_stk.encode_stake(unlock, pkh)), 0),
            (script.script_op_return(pos.encode_register(pub)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - BOND - FEE),
        ], self.funder)
        b = miner.create_block_template(chain, None, self.funder.script_p2pkh)
        b.txs.append(tx)
        b.compute_merkle()
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)
        # registered + bonded, but weight is zero inside the delay window
        self.assertEqual(self.pos._eligible_bond(pkh), 0)
        e = chain.get_block_index(110 if chain.height >= 110 else
                                  chain.height)
        # find a checkpoint height <= tip
        h = (chain.height // 10) * 10
        e = chain.get_block_index(h)
        res = self.pos.add_vote(self._vote(key, h, e.hash))
        self.assertFalse(res["accepted"])


class TestEquivocation(PosFixture):
    def test_double_vote_slashes(self):
        # second validator halves val's weight share -> no finality yet
        self._add_validator(WalletKey(33))       # -> height 107
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cpA = self.chain.get_block_index(110)
        res = self.pos.add_vote(self._vote(self.val, 110, cpA.hash))
        self.assertTrue(res["accepted"])
        self.assertNotIn(110, self.pos.finalized)   # 1/2 < 2/3 quorum

        # heavier side branch from height 107 (both validator blocks stay)
        e = self.chain.get_block_index(107)
        for _ in range(5):                         # 108..112 beats 108..110
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        self.assertNotEqual(self.chain.active[110].hash, cpA.hash)
        cpB = self.chain.get_block_index(110)
        res = self.pos.add_vote(self._vote(self.val, 110, cpB.hash))
        self.assertFalse(res["accepted"])
        self.assertTrue(res.get("slashed"))
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        self.assertTrue(self.pos.validators[pub]["slashed"])
        self.assertEqual(len(self.pos.slash_events), 1)


class TestReorgGuard(PosFixture):
    def test_finalized_reorg_rejected(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.pos.add_vote(self._vote(self.val, 110, cp.hash))
        self.assertIn(110, self.pos.finalized)

        # side branch from 109: block@110 ties, block@111 would reorg
        e = self.chain.get_block_index(109)
        side = mine_on(self.chain, e, self.funder)     # height 110, tie
        e = self.chain.index[side.hash()]
        with self.assertRaises(ChainError):
            mine_on(self.chain, e, self.funder)        # height 111 -> reorg
        # tip untouched: finalized checkpoint still active
        self.assertEqual(self.chain.tip.height, 110)
        self.assertEqual(self.chain.active[110].hash, cp.hash)

    def test_shallow_reorg_allowed(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.pos.add_vote(self._vote(self.val, 110, cp.hash))
        mine_block(self.chain, self.funder)            # 111
        mine_block(self.chain, self.funder)            # 112 (tip)
        # real reorg forking at 111: disconnects only 112
        e = self.chain.get_block_index(111)
        for _ in range(2):                             # 112', 113'
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        self.assertEqual(self.chain.height, 113)
        self.assertIn(110, self.pos.finalized)
        self.assertEqual(self.pos.finalized[110], cp.hash)


class TestCommittedVotes(PosFixture):
    """Attestations committed inside blocks via POSV OP_RETURN outputs."""

    def _commit_votes(self, votes):
        """Mine a block carrying `votes` in a POSV OP_RETURN tx."""
        chain = self.chain
        (ck, coin), = mature_coinbases(chain)[:1]
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(
                pos.encode_votes_payload(votes)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        b = miner.create_block_template(chain, None, self.funder.script_p2pkh)
        b.txs.append(tx)
        b.compute_merkle()
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)
        return b

    def test_committed_vote_finalizes(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        vote = self._vote(self.val, 110, cp.hash)
        carrier = self._commit_votes([vote])       # block 111
        self.assertEqual(self.chain.height, 111)
        self.assertEqual(self.pos.finalized.get(110), cp.hash)
        self.assertTrue(pos.verify_vote(self.chain.params, vote))
        listed = self.pos.votes_for(110)
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0]["finalized"])

    def test_reorg_voids_committed_votes(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        # second validator so the single vote does NOT finalize
        self._add_validator(WalletKey(55))
        while self.chain.height < 112:
            mine_block(self.chain, self.funder)
        cp2 = self.chain.get_block_index(110)
        vote = self._vote(self.val, 110, cp2.hash)
        self._commit_votes([vote])                  # carrier ~114
        self.assertNotIn(110, self.pos.finalized)   # 1/2 < 2/3
        self.assertTrue(self.pos.votes_for(110))

        # heavier side branch disconnects the carrier block
        e = self.chain.get_block_index(
            self.chain.height - 2)
        for _ in range(3):
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        self.assertFalse(self.pos.votes_for(110))

    def test_committed_duplicate_rejected(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        vote = self._vote(self.val, 110, cp.hash)
        self._commit_votes([vote])
        # same vote committed again in a later block -> duplicate, no crash
        self._commit_votes([vote])
        self.assertEqual(len(self.pos.votes_for(110)), 1)

    def test_garbage_posv_payload_ignored(self):
        chain = self.chain
        (ck, coin), = mature_coinbases(chain)[:1]
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(b"POS" + b"\x01\x03" + b"\xff" * 40), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        b = miner.create_block_template(chain, None, self.funder.script_p2pkh)
        b.txs.append(tx)
        b.compute_merkle()
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)                          # must not raise
        self.assertFalse(self.pos.votes_for())


class TestSlashAccounting(PosFixture):
    def test_confiscation_accounted(self):
        self._add_validator(WalletKey(33))
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cpA = self.chain.get_block_index(110)
        self.pos.add_vote(self._vote(self.val, 110, cpA.hash))
        e = self.chain.get_block_index(107)
        for _ in range(5):
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        cpB = self.chain.get_block_index(110)
        self.pos.add_vote(self._vote(self.val, 110, cpB.hash))
        st = self.pos.status()
        self.assertEqual(st["confiscated_sats"], BOND)
        self.assertEqual(self.pos.slash_events[0]["confiscated_sats"], BOND)


class TestRewardSplit(unittest.TestCase):
    """Consensus-enforced validator pool share in the coinbase."""

    POOL_SPK = None

    def setUp(self):
        self.pool_key = WalletKey(77)
        self.POOL_SPK = self.pool_key.script_p2pkh
        self.params = replace(
            constants.REGTEST,
            validator_pool_spk=self.POOL_SPK,
            pos_subsidy_share_bps=500,     # 5%
            pos_fee_share_bps=2000)       # 20%
        self.chain = Blockchain(self.params)
        self.key = WalletKey(5)
        for _ in range(105):
            mine_block(self.chain, self.key)

    def _pool_paid(self, block):
        return sum(o.value for o in block.txs[0].vout
                   if o.script_pubkey == self.POOL_SPK)

    def test_coinbase_pays_pool_share(self):
        tip = self.chain.blocks[self.chain.tip.hash]
        subsidy = self.chain.subsidy(self.chain.height)
        self.assertEqual(self._pool_paid(tip),
                         subsidy * 500 // 10000)   # no fees in regtest blocks
        miner_out = tip.txs[0].vout[0]
        self.assertEqual(
            miner_out.value + self._pool_paid(tip), subsidy)

    def test_missing_pool_output_rejected(self):
        b = miner.create_block_template(self.chain, None,
                                        self.key.script_p2pkh)
        b.txs[0].vout = [o for o in b.txs[0].vout
                         if o.script_pubkey != self.POOL_SPK]
        b.compute_merkle()
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_underpaid_pool_rejected(self):
        b = miner.create_block_template(self.chain, None,
                                        self.key.script_p2pkh)
        for o in b.txs[0].vout:
            if o.script_pubkey == self.POOL_SPK:
                o.value -= 1
        b.compute_merkle()
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)


if __name__ == "__main__":
    unittest.main()
