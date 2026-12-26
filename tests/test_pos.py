"""PoS finality layer tests (alpha/pos.py).

Covers: registration + bond accounting, attestation validation,
stake-weighted 2/3 quorum finality, the reorg finality guard,
equivocation slashing, and chain replay/undo integrity.
"""

import unittest
from dataclasses import replace

from alpha import constants, crypto, miner, pos, pqc, script, utils
from alpha.block import Block, BlockHeader
from alpha.blockchain import Blockchain, ChainError
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import WalletKey

BOND = 100_000_000          # 1 ALPHA
FEE = 2000


def fresh_chain(params=constants.REGTEST):
    return Blockchain(params)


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


def mature_coinbases(chain, spk=None):
    """Mature coinbase UTXOs. `spk` filters to a specific payout script —
    needed on pool-split chains where coinbases have a 2nd pool output."""
    return [(k, c) for k, c in chain.utxo.items()
            if c.is_coinbase and chain.height - c.height >= 100
            and (spk is None or c.txout.script_pubkey == spk)]


class PosFixture(unittest.TestCase):
    """Regtest chain at height 102: val bonded (1 ALPHA) + registered."""

    PARAMS = constants.REGTEST
    UNLOCK_OFFSET = 5000
    val = WalletKey(22)

    def setUp(self):
        self.chain = Blockchain(self.PARAMS)
        self.pos = pos.PosDB(self.PARAMS, self.chain)
        self.chain.posdb = self.pos   # consensus bond-seizure rule
        self.chain.on_block_connected = (
            lambda b, e, lookup, _txo=None:
                self.pos.apply_block(b, e.height, lookup))
        self.chain.on_block_disconnected = (
            lambda e: self.pos.unapply_block(e))
        self.chain.finality_guard = (
            lambda fork: self.pos.is_reorg_safe(fork.height))
        self.funder = WalletKey(11)
        for _ in range(105):
            mine_block(self.chain, self.funder)
        self.unlock = self._add_validator(
            self.val, unlock_offset=self.UNLOCK_OFFSET)

    def _mine_block_txs(self, txs, fees, connect=True):
        """Mine a block carrying `txs` with an exact-fee coinbase.

        Needed because create_block_template only knows mempool fees —
        hand-appended txs would leave the coinbase (and the PoS pool
        share) stale. Mirrors mine_on()'s header construction.
        `connect=False` returns the mined block without adding it."""
        chain = self.chain
        _SIDE_TAG[0] += 1
        height = chain.height + 1
        cb = miner.create_coinbase(
            height, chain.params, self.funder.script_p2pkh, fees,
            extra_data=b"/Alpha/" + _SIDE_TAG[0].to_bytes(4, "little"),
            subsidy=chain.subsidy(height))
        blk = Block(txs=[cb] + list(txs))
        blk.header = BlockHeader(
            version=constants.BLOCK_VERSION, prev_hash=chain.tip.hash,
            merkle=b"\x00" * 32,
            timestamp=max(utils.now(), chain.tip.median_time_past() + 1),
            bits=chain.next_work_required(chain.tip), nonce=0)
        blk.compute_merkle()
        assert miner.mine_block(blk, chain.params.pow_limit_bits)
        if connect:
            chain.add_block(blk)
        return blk

    def _add_validator(self, key, unlock_offset=5000, delegate_pub=None):
        """Bond `key` with BOND sats (POSBOND, unlock=tip+offset) +
        register pubkey. `delegate_pub` attributes weight to another
        validator. One tx carries bond + register payloads."""
        chain = self.chain
        coins = mature_coinbases(chain, self.funder.script_p2pkh)
        assert coins, "need a mature coinbase"
        (coin_key, coin), = coins[:1]
        unlock = chain.height + unlock_offset
        pkh = key.pubkey_hash
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        tx = sign_tx(coin_key[0], coin_key[1], [
            (pos.posbond_spk(unlock), BOND),
            (script.script_op_return(
                pos.encode_bond(unlock, pkh, delegate_pub)), 0),
            (script.script_op_return(pos.encode_register(pub)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - BOND - FEE),
        ], self.funder)
        self._mine_block_txs([tx], FEE)
        return unlock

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

    def test_finality_allows_catchup_when_tip_is_behind(self):
        """A stored checkpoint must not freeze a node whose tip is behind it."""
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.pos.finalized[110] = cp.hash
        # Pretend reload stopped before the checkpoint block.
        self.chain.active = self.chain.active[:110]
        self.assertEqual(self.chain.height, 109)
        self.assertTrue(self.pos.is_reorg_safe(109))


    def test_unbonding_delay_excludes_short_lock(self):
        """Stake exitable within pos_unbonding_delay blocks earns no
        voting weight — prevents bond-then-instant-exit."""
        chain = self.chain
        key = WalletKey(44)
        (ck, coin), = mature_coinbases(
            chain, self.funder.script_p2pkh)[:1]
        unlock = chain.height + self.pos.unbond_delay   # == horizon: excluded
        pkh = key.pubkey_hash
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        tx = sign_tx(ck[0], ck[1], [
            (pos.posbond_spk(unlock), BOND),
            (script.script_op_return(pos.encode_bond(unlock, pkh)), 0),
            (script.script_op_return(pos.encode_register(pub)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - BOND - FEE),
        ], self.funder)
        self._mine_block_txs([tx], FEE)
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
        (ck, coin), = mature_coinbases(
            chain, self.funder.script_p2pkh)[:1]
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(
                pos.encode_votes_payload(votes)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        return self._mine_block_txs([tx], FEE)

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
        (ck, coin), = mature_coinbases(
            chain, self.funder.script_p2pkh)[:1]
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(b"POS" + b"\x01\x03" + b"\xff" * 40), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        self._mine_block_txs([tx], FEE)             # must not raise
        self.assertFalse(self.pos.votes_for())


class TestCommittee(PosFixture):
    """Deterministic committee sampling (pos_committee_size > 0)."""

    PARAMS = replace(constants.REGTEST, pos_committee_size=1)

    def test_only_committee_member_can_finalize(self):
        self._add_validator(WalletKey(33))
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        com = self.pos._committee(110)
        self.assertEqual(len(com), 1)
        keys = {crypto.serialize_pubkey(k.pubkey_point, True): k
                for k in (self.val, WalletKey(33))}
        accepted = rejected = 0
        for pub, key in keys.items():
            res = self.pos.add_vote(self._vote(key, 110, cp.hash))
            if pub in com:
                self.assertTrue(res["accepted"])
                accepted += 1
            else:
                self.assertFalse(res["accepted"])
                rejected += 1
        self.assertEqual((accepted, rejected), (1, 1))
        # committee member's bond IS the whole committee weight -> quorum
        self.assertEqual(self.pos.finalized.get(110), cp.hash)


class TestBondSeizure(PosFixture):
    """Consensus bond spends: owner-only, pool-only-when-slashed."""

    POOL_KEY = WalletKey(77)
    PARAMS = replace(constants.REGTEST,
                     validator_pool_spk=POOL_KEY.script_p2pkh)
    UNLOCK_OFFSET = 15          # short lock so tests can reach unlock

    def _bond_spend_tx(self, unlock, dest_spk, fee=FEE, locktime=None):
        """Anyone-can-spend CLTV spend of the tracked bond outpoint."""
        (key, posn), = self.pos.positions.items()
        amount = posn["amount"]
        tx = Transaction(version=2)
        tx.vin = [TxIn(OutPoint(key[0], key[1]), script_sig=b"",
                       sequence=0xFFFFFFFD)]
        tx.vout = [TxOut(amount - fee, dest_spk)]
        tx.locktime = unlock if locktime is None else locktime
        return tx

    def _mine_with_tx(self, tx):
        # mined but NOT connected — caller decides accept/reject
        return self._mine_block_txs([tx], FEE, connect=False)

    def _mine_past_unlock(self):
        while self.chain.height <= self.unlock:
            mine_block(self.chain, self.funder)

    def test_owner_unstake_allowed(self):
        self._mine_past_unlock()
        tx = self._bond_spend_tx(
            self.unlock, script.script_p2pkh(self.val.pubkey_hash))
        self.chain.add_block(self._mine_with_tx(tx))
        self.assertFalse(self.pos.positions)   # position closed

    def test_early_spend_fails_cltv(self):
        # locktime below unlock -> CLTV rejects regardless of outputs
        tx = self._bond_spend_tx(
            self.unlock, script.script_p2pkh(self.val.pubkey_hash),
            locktime=self.chain.height)   # final, but < unlock
        b = self._mine_with_tx(tx)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_thief_destination_rejected(self):
        self._mine_past_unlock()
        thief = WalletKey(99)
        tx = self._bond_spend_tx(self.unlock,
                                 script.script_p2pkh(thief.pubkey_hash))
        with self.assertRaises(ChainError):
            self.chain.add_block(self._mine_with_tx(tx))

    def test_pool_payment_rejected_before_slash(self):
        self._mine_past_unlock()
        tx = self._bond_spend_tx(self.unlock, self.PARAMS.validator_pool_spk)
        with self.assertRaises(ChainError):
            self.chain.add_block(self._mine_with_tx(tx))

    def test_slashed_bond_seized_to_pool(self):
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        self.pos._slash(pub, self.chain.height, "test-equivocation", {})
        self._mine_past_unlock()
        tx = self._bond_spend_tx(self.unlock, self.PARAMS.validator_pool_spk)
        self.chain.add_block(self._mine_with_tx(tx))
        self.assertFalse(self.pos.positions)

    def test_mixed_bond_spends_rejected(self):
        # second bond for another owner; combining both in one tx must fail
        self._add_validator(WalletKey(44), unlock_offset=15)
        self._mine_past_unlock()
        mine_block(self.chain, self.funder)      # tip > both unlocks
        (k1, p1), (k2, p2) = list(self.pos.positions.items())[:2]
        locktime = max(p1["unlock"], p2["unlock"])
        self.assertLess(locktime, self.chain.height)   # tx stays final
        tx = Transaction(version=2)
        tx.vin = [
            TxIn(OutPoint(k1[0], k1[1]), script_sig=b"",
                 sequence=0xFFFFFFFD),
            TxIn(OutPoint(k2[0], k2[1]), script_sig=b"",
                 sequence=0xFFFFFFFD)]
        tx.vout = [TxOut(p1["amount"] + p2["amount"] - 2000,
                         script.script_p2pkh(self.val.pubkey_hash))]
        tx.locktime = locktime
        with self.assertRaises(ChainError):
            self.chain.add_block(self._mine_with_tx(tx))


class TestDelegation(PosFixture):
    """Delegated bonds: weight follows the delegate, funds stay with
    the funder, seizure follows the delegate's slash."""

    def test_delegated_weight_counts_for_delegate(self):
        delegator = WalletKey(88)
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        before = self.pos._eligible_bond(self.val.pubkey_hash)
        self._add_validator(delegator, delegate_pub=val_pub)
        after = self.pos._eligible_bond(self.val.pubkey_hash)
        self.assertEqual(after - before, BOND)
        # delegator's own validator identity gets nothing
        self.assertEqual(
            self.pos._eligible_bond(delegator.pubkey_hash), 0)

    def test_delegated_bond_still_pays_funder(self):
        # position owner pkh is the delegator's — unstake goes to them
        delegator = WalletKey(88)
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        self._add_validator(delegator, unlock_offset=15,
                            delegate_pub=val_pub)
        rec = next(p for p in self.pos.positions.values()
                   if p.get("delegate") == val_pub)
        self.assertEqual(rec["pkh"], delegator.pubkey_hash)

    def test_delegated_bond_seized_when_delegate_slashed(self):
        delegator = WalletKey(88)
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        self.pos._slash(val_pub, self.chain.height, "test", {})
        # delegated position: owner pkh not slashed, delegate is -> pool ok
        self._add_validator(delegator, unlock_offset=15,
                            delegate_pub=val_pub)
        # emulate TestBondSeizure spend path manually is complex here;
        # assert the consensus predicate directly instead
        rec = next(p for p in self.pos.positions.values()
                   if p.get("delegate") == val_pub)
        self.assertTrue(self.pos.is_slashed_position(rec))


class TestDelegatorRewards(PosFixture):
    """Delegated-weight rewards: delegators earn a pro-rata share
    (pos_delegator_share_bps) claimable via OP_CLAIMD."""

    POOL_KEY = WalletKey(77)
    PARAMS = replace(constants.REGTEST,
                     validator_pool_spk=POOL_KEY.script_p2pkh,
                     pos_delegator_share_bps=8000)   # 80% to delegators

    def _setup_delegation(self):
        """val self-bonds BOND; delegator bonds BOND delegated to val."""
        self.delegator = WalletKey(88)
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        self._add_validator(self.delegator, delegate_pub=val_pub)
        return val_pub

    def _finalize(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.assertTrue(self.pos.add_vote(
            self._vote(self.val, 110, cp.hash))["accepted"])
        self.assertIn(110, self.pos.finalized)

    def test_delegated_weight_shares_rewards(self):
        self._setup_delegation()
        self._finalize()
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        op = self.pos.rewards.get(val_pub, 0)
        dele = self.pos.delegator_rewards.get(
            self.delegator.pubkey_hash, 0)
        self.assertGreater(op, 0)
        self.assertGreater(dele, 0)
        # equal self/delegated weight -> del_amt = amt/2;
        # delegator gets 80% of that = 40% of amt; operator 60%.
        self.assertAlmostEqual(dele / (op + dele), 0.4, delta=0.02)
        # conservation: operator + delegator + dust = epoch inflow
        epoch = sum(a for h, a in self.pos.inflow_by_height.items()
                    if h <= 110)
        self.assertEqual(op + dele + self.pos.undistributed_sats, epoch)
        st = self.pos.status()
        self.assertEqual(st["delegator_rewards_total_sats"], dele)

    def test_undelegated_validator_keeps_all(self):
        # no delegation -> everything stays with the operator
        self._finalize()
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        self.assertGreater(self.pos.rewards.get(val_pub, 0), 0)
        self.assertEqual(self.pos.delegator_rewards, {})

    def test_second_bond_topup_no_reregister(self):
        """Staking more later = another posbond; no re-register needed,
        weight simply adds."""
        self._add_validator(self.val)          # top-up second bond
        self.assertEqual(len(self.pos.validators), 1)
        self.assertEqual(
            self.pos._eligible_bond(self.val.pubkey_hash), 2 * BOND)
        self.assertEqual(len(self.pos.positions), 2)

    def test_delegator_claim_pays_owner(self):
        self._setup_delegation()
        self._finalize()
        (ck, coin), = mature_coinbases(
            self.chain, self.PARAMS.validator_pool_spk)[:1]
        earned = self.pos.delegator_rewards[
            self.delegator.pubkey_hash]
        amount = min(earned, coin.txout.value - FEE - 1000)
        self.assertGreater(amount, 0)
        # pool-funded claim tx carrying OP_CLAIMD signed by delegator
        payload = pos.encode_claimd(
            self.delegator.priv, self.chain.params,
            amount, self.delegator.pubkey_hash)
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(payload), 0),
            (script.script_p2pkh(self.delegator.pubkey_hash), amount),
            (self.PARAMS.validator_pool_spk,
             coin.txout.value - amount - FEE)], self.POOL_KEY)
        before = self.pos.claimed_sats
        bal_before = self.pos.delegator_rewards[
            self.delegator.pubkey_hash]
        self._mine_block_txs([tx], FEE)
        self.assertEqual(
            self.pos.delegator_rewards.get(
                self.delegator.pubkey_hash, 0),
            bal_before - amount)
        self.assertEqual(self.pos.claimed_sats, before + amount)

    def test_delegator_claim_excess_rejected(self):
        self._setup_delegation()
        self._finalize()
        amount = self.pos.delegator_rewards[
            self.delegator.pubkey_hash] + 1
        coins = mature_coinbases(self.chain,
                                 self.PARAMS.validator_pool_spk)
        (ck, coin), = coins[:1]
        payload = pos.encode_claimd(
            self.delegator.priv, self.chain.params,
            amount, self.delegator.pubkey_hash)
        tx = Transaction(version=2)
        tx.vin = [TxIn(OutPoint(ck[0], ck[1]), sequence=0xFFFFFFFD)]
        tx.vout = [TxOut(0, script.script_op_return(payload)),
                   TxOut(coin.txout.value - FEE,
                         self.PARAMS.validator_pool_spk)]
        sh = tx.signature_hash(self.POOL_KEY.script_p2pkh, 0, 1)
        sig = crypto.ecdsa_sign_der(sh, self.POOL_KEY.priv) + b"\x01"
        tx.vin[0].script_sig = script.push_data(sig) + \
            script.push_data(self.POOL_KEY.pubkey)
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)


class TestRewards(PosFixture):
    """Pool inflow -> pro-rata voter rewards at finality."""

    POOL_KEY = WalletKey(77)
    PARAMS = replace(constants.REGTEST,
                     validator_pool_spk=POOL_KEY.script_p2pkh)

    def test_rewards_accrued_at_finality(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.assertTrue(self.pos.inflow_by_height)   # pool payments seen
        self.pos.add_vote(self._vote(self.val, 110, cp.hash))
        self.assertIn(110, self.pos.finalized)
        val_pub = crypto.serialize_pubkey(
            self.val.pubkey_point, True)
        epoch_inflow = sum(a for h, a in
                           self.pos.inflow_by_height.items() if h <= 110)
        earned = self.pos.rewards.get(val_pub, 0)
        self.assertGreater(earned, 0)
        # single voter takes the whole epoch minus rounding dust
        self.assertEqual(earned + self.pos.undistributed_sats,
                         epoch_inflow)
        st = self.pos.status()
        self.assertEqual(st["rewards_total_sats"], earned)
        self.assertEqual(st["pool_inflow_sats"],
                         sum(self.pos.inflow_by_height.values()))

    def test_rewards_split_pro_rata(self):
        self._add_validator(WalletKey(33))       # equal second bond
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.pos.add_vote(self._vote(self.val, 110, cp.hash))
        self.pos.add_vote(self._vote(WalletKey(33), 110, cp.hash))
        self.assertIn(110, self.pos.finalized)
        p1 = crypto.serialize_pubkey(self.val.pubkey_point, True)
        p2 = crypto.serialize_pubkey(WalletKey(33).pubkey_point, True)
        r1, r2 = (self.pos.rewards.get(p, 0) for p in (p1, p2))
        self.assertAlmostEqual(r1, r2, delta=BOND)   # ~equal weights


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

    def test_split_is_95_5_subsidy_and_80_20_fees(self):
        """Miner keeps 95% of subsidy and 80% of fees; pool takes the rest."""
        from alpha.pos import pool_share
        subsidy = 10 * constants.COIN
        fees = 10_000
        pool = pool_share(self.params, subsidy, fees, height=1)
        self.assertEqual(pool, subsidy * 500 // 10000
                         + fees * 2000 // 10000)
        self.assertEqual(subsidy + fees - pool,
                         subsidy * 9500 // 10000 + fees * 8000 // 10000)

    def test_mainnet_pool_starts_at_activation_height(self):
        """Historical mainnet blocks pay the miner 100%. The split
        starts at pos_pool_activation_height and not before."""
        from alpha.pos import pool_share
        p = constants.MAINNET
        act = p.pos_pool_activation_height
        self.assertEqual(act, 210240)
        self.assertIsNotNone(p.validator_pool_spk)
        subsidy = 10 * constants.COIN
        self.assertEqual(pool_share(p, subsidy, 5000, act - 1), 0)
        self.assertEqual(pool_share(p, subsidy, 5000, None), 0)
        self.assertEqual(
            pool_share(p, subsidy, 5000, act),
            subsidy * 500 // 10000 + 5000 * 2000 // 10000)

    def test_activation_height_gates_coinbase(self):
        params = replace(constants.REGTEST, pos_pool_activation_height=3)
        chain = Blockchain(params)
        key = WalletKey(9)
        for _ in range(2):
            mine_block(chain, key)
        # heights 1 and 2: no pool output required
        for h in (1, 2):
            block = chain.get_block(chain.get_block_index(h).hash)
            self.assertEqual(
                sum(o.value for o in block.txs[0].vout
                    if o.script_pubkey == params.validator_pool_spk), 0)
        b = miner.create_block_template(chain, None, key.script_p2pkh)
        paid = sum(o.value for o in b.txs[0].vout
                   if o.script_pubkey == params.validator_pool_spk)
        self.assertEqual(paid, chain.subsidy(3) * 500 // 10000)
        # stripping the pool output at the activation height is invalid
        b.txs[0].vout = [o for o in b.txs[0].vout
                         if o.script_pubkey != params.validator_pool_spk]
        b.compute_merkle()
        assert miner.mine_block(b, params.pow_limit_bits)
        with self.assertRaises(ChainError):
            chain.add_block(b)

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


class TestRewardClaims(PosFixture):
    """On-chain reward claims (OP_CLAIM / POSR, Phase 6f)."""

    POOL_KEY = WalletKey(77)
    PARAMS = replace(constants.REGTEST,
                     validator_pool_spk=POOL_KEY.script_p2pkh)

    def _accrue(self):
        """Drive chain to a finalized checkpoint so rewards exist."""
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.assertTrue(self.pos.add_vote(
            self._vote(self.val, 110, cp.hash))["accepted"])
        self.assertIn(110, self.pos.finalized)
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        earned = self.pos.rewards.get(pub, 0)
        self.assertGreater(earned, 0)
        return pub, earned

    def _pool_coin(self):
        coins = mature_coinbases(self.chain,
                                 self.PARAMS.validator_pool_spk)
        self.assertTrue(coins, "need a mature pool UTXO")
        return coins[0]

    def _claim_tx(self, amount, payload=None, funder_spk=None,
                  sign_key=None, extra_outs=None):
        """Claim tx spending one pool UTXO (or `funder_spk` coin when
        given, to test the funding rule)."""
        if funder_spk is not None:
            (ck, coin), = mature_coinbases(
                self.chain, funder_spk)[:1]
            sk = self.funder
        else:
            ck, coin = self._pool_coin()
            sk = sign_key or self.POOL_KEY
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        pkh = self.val.pubkey_hash
        if payload is None:
            payload = pos.encode_claim(self.val.priv, self.chain.params,
                                       amount, pkh)
        change = coin.txout.value - amount - FEE
        vout = [(script.script_op_return(payload), 0),
                (script.script_p2pkh(pkh), amount),
                (self.PARAMS.validator_pool_spk
                 if funder_spk is None else funder_spk, change)]
        if extra_outs:
            vout += extra_outs
        return sign_tx(ck[0], ck[1], vout, sk)

    def _pub(self):
        return crypto.serialize_pubkey(self.val.pubkey_point, True)

    def test_valid_claim_debits_rewards(self):
        pub, earned = self._accrue()
        ck, coin = self._pool_coin()
        amount = min(earned // 2, coin.txout.value - FEE - 1000)
        self.assertGreater(amount, 0)
        before = self.pos.claimed_sats
        tx = self._claim_tx(amount)
        self._mine_block_txs([tx], FEE)
        self.assertEqual(self.pos.rewards.get(pub, 0), earned - amount)
        self.assertEqual(self.pos.claimed_sats, before + amount)
        st = self.pos.status()
        self.assertEqual(st["claimed_sats"], before + amount)

    def test_claim_exceeding_rewards_rejected(self):
        pub, earned = self._accrue()
        # claim amount exceeds rewards AND any single pool UTXO, so the
        # tx carries only the OP_RETURN + a pool change output
        ck, coin = self._pool_coin()
        payload = pos.encode_claim(
            self.val.priv, self.chain.params, earned + 1,
            self.val.pubkey_hash)
        tx = Transaction(version=2)
        tx.vin = [TxIn(OutPoint(ck[0], ck[1]), sequence=0xFFFFFFFD)]
        tx.vout = [TxOut(0, script.script_op_return(payload)),
                   TxOut(coin.txout.value - FEE,
                         self.PARAMS.validator_pool_spk)]
        sh = tx.signature_hash(self.POOL_KEY.script_p2pkh, 0, 1)
        sig = crypto.ecdsa_sign_der(sh, self.POOL_KEY.priv) + b"\x01"
        tx.vin[0].script_sig = (script.push_data(sig)
                                + script.push_data(self.POOL_KEY.pubkey))
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)
        self.assertEqual(self.pos.rewards.get(pub, 0), earned)

    def test_unfunded_claim_rejected(self):
        pub, earned = self._accrue()
        amount = min(earned // 4, 1_000_000)
        tx = self._claim_tx(
            amount, funder_spk=self.funder.script_p2pkh,
            sign_key=self.funder)
        # change output goes back to funder, not pool — still unfunded
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)
        self.assertEqual(self.pos.rewards.get(pub, 0), earned)

    def test_wrong_destination_rejected(self):
        pub, earned = self._accrue()
        amount = min(earned // 4, 1_000_000)
        # payload names the funder as claimant but tx pays the validator
        payload = pos.encode_claim(
            self.val.priv, self.chain.params, amount,
            self.funder.pubkey_hash)
        tx = self._claim_tx(amount, payload=payload)
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)
        self.assertEqual(self.pos.rewards.get(pub, 0), earned)

    def test_bad_signature_rejected(self):
        pub, earned = self._accrue()
        amount = min(earned // 4, 1_000_000)
        attacker = WalletKey(99)
        pkh = self.val.pubkey_hash
        sig = crypto.ecdsa_sign_der(
            pos.claim_digest(self.chain.params, pub, amount, pkh),
            attacker.priv)                     # signed by wrong key
        payload = (pos.MAGIC + bytes([pos.VERSION, pos.OP_CLAIM])
                   + pub + amount.to_bytes(8, "little") + pkh
                   + bytes([len(sig)]) + sig)
        tx = self._claim_tx(amount, payload=payload)
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)

    def test_slashed_validator_cannot_claim(self):
        pub, earned = self._accrue()
        self.pos.validators[pub]["slashed"] = True
        amount = min(earned // 4, 1_000_000)
        tx = self._claim_tx(amount)
        with self.assertRaises(ChainError):
            self._mine_block_txs([tx], FEE)

    def test_reorg_restores_claimed_rewards(self):
        pub, earned = self._accrue()
        ck, coin = self._pool_coin()
        amount = min(earned // 2, coin.txout.value - FEE - 1000)
        claim_blk = self._mine_block_txs([self._claim_tx(amount)], FEE)
        self.assertEqual(self.pos.rewards.get(pub, 0), earned - amount)
        # heavier side branch disconnects the claim block
        e = self.chain.get_block_index(self.chain.height - 1)
        for _ in range(3):
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        self.assertEqual(self.pos.rewards.get(pub, 0), earned)
        self.assertEqual(self.pos.claimed_sats, 0)


class TestKeyRotation(PosFixture):
    """Validator key rotation (OP_ROTATE, Phase 6f)."""

    POOL_KEY = WalletKey(77)
    PARAMS = replace(constants.REGTEST,
                     validator_pool_spk=POOL_KEY.script_p2pkh)

    def _pub(self, key):
        return crypto.serialize_pubkey(key.pubkey_point, True)

    def _rotate_tx(self, old_key, new_key, payload=None):
        (ck, coin), = mature_coinbases(
            self.chain, self.funder.script_p2pkh)[:1]
        if payload is None:
            payload = pos.encode_rotate(
                old_key.priv, self.chain.params, self._pub(new_key))
        tx = sign_tx(ck[0], ck[1], [
            (script.script_op_return(payload), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        return self._mine_block_txs([tx], FEE)

    def test_rotation_transfers_weight_and_identity(self):
        new_key = WalletKey(44)
        old_pub, new_pub = self._pub(self.val), self._pub(new_key)
        self._rotate_tx(self.val, new_key)
        old, new = self.pos.validators[old_pub], self.pos.validators[new_pub]
        self.assertFalse(old["active"])
        self.assertEqual(old["rotated_to"], utils.hash_to_hex(new_pub))
        self.assertTrue(new["active"])
        # inherited bond pkh -> self-bonded weight follows the rotation
        self.assertEqual(pos.PosDB._bond_pkh(new), self.val.pubkey_hash)
        self.assertEqual(
            self.pos._eligible_bond(pos.PosDB._bond_pkh(new)), BOND)
        # and the new identity is fully eligible to validate
        self.assertIsNotNone(self.pos._validator_for_pubkey(new_pub))

    def test_rotation_moves_accrued_rewards(self):
        while self.chain.height < 110:
            mine_block(self.chain, self.funder)
        cp = self.chain.get_block_index(110)
        self.assertTrue(self.pos.add_vote(
            self._vote(self.val, 110, cp.hash))["accepted"])
        old_pub, new_pub = self._pub(self.val), self._pub(WalletKey(45))
        earned = self.pos.rewards.get(old_pub, 0)
        self.assertGreater(earned, 0)
        self._rotate_tx(self.val, WalletKey(45))
        self.assertNotIn(old_pub, self.pos.rewards)
        self.assertEqual(self.pos.rewards.get(new_pub, 0), earned)

    def test_delegated_weight_follows_rotation(self):
        delegatee = WalletKey(33)
        self._add_validator(delegatee, delegate_pub=self._pub(self.val))
        new_key = WalletKey(46)
        new_pub = self._pub(new_key)
        self._rotate_tx(self.val, new_key)
        rec = next(p for p in self.pos.positions.values()
                   if p.get("delegate") == new_pub)
        self.assertIsNotNone(rec)

    def test_bad_signature_rotation_ignored(self):
        new_key = WalletKey(47)
        old_pub, new_pub = self._pub(self.val), self._pub(new_key)
        attacker = WalletKey(99)
        sig = crypto.ecdsa_sign_der(
            pos.rotate_digest(self.chain.params, old_pub, new_pub),
            attacker.priv)
        payload = (pos.MAGIC + bytes([pos.VERSION, pos.OP_ROTATE])
                   + old_pub + new_pub + bytes([len(sig)]) + sig)
        self._rotate_tx(self.val, new_key, payload=payload)
        self.assertTrue(self.pos.validators[old_pub]["active"])
        self.assertNotIn(new_pub, self.pos.validators)

    def test_rotation_to_existing_validator_ignored(self):
        other = WalletKey(33)
        self._add_validator(other)
        other_pub = self._pub(other)
        old_pub = self._pub(self.val)
        self._rotate_tx(self.val, other)
        self.assertTrue(self.pos.validators[old_pub]["active"])
        self.assertNotIn("rotated_to", self.pos.validators[old_pub])

    def test_slashed_validator_cannot_rotate(self):
        old_pub = self._pub(self.val)
        self.pos.validators[old_pub]["slashed"] = True
        new_key = WalletKey(48)
        self._rotate_tx(self.val, new_key)
        self.assertTrue(self.pos.validators[old_pub]["slashed"])
        self.assertNotIn(self._pub(new_key), self.pos.validators)

    def test_reorg_restores_rotation(self):
        new_key = WalletKey(49)
        old_pub, new_pub = self._pub(self.val), self._pub(new_key)
        self._rotate_tx(self.val, new_key)
        self.assertFalse(self.pos.validators[old_pub]["active"])
        e = self.chain.get_block_index(self.chain.height - 1)
        for _ in range(3):
            b = mine_on(self.chain, e, self.funder)
            e = self.chain.index[b.hash()]
        self.assertTrue(self.pos.validators[old_pub]["active"])
        self.assertNotIn("rotated_to", self.pos.validators[old_pub])
        self.assertNotIn(new_pub, self.pos.validators)


class TestPosPersistence(unittest.TestCase):
    """pos.json round-trip: hash_to_hex keys must decode back to the
    same bytes (regression — bytes.fromhex alone left keys reversed,
    creating ghost validators and inflating quorum after restart)."""

    def test_save_load_roundtrip(self):
        import tempfile
        chain = fresh_chain()
        val = WalletKey(22)
        pub = crypto.serialize_pubkey(val.pubkey_point, True)
        bh = b"\x42" * 32
        with tempfile.TemporaryDirectory() as d:
            p1 = pos.PosDB(constants.REGTEST, chain, d)
            p1.validators[pub] = {"pkh": val.pubkey_hash, "active": True,
                                  "registered": 7, "slashed": False,
                                  "rotated_to": None, "bond_pkh": None}
            p1.rewards[pub] = 12345
            p1.finalized[50] = bh
            p1._save()
            p2 = pos.PosDB(constants.REGTEST, chain, d)
            self.assertIn(pub, p2.validators)
            self.assertEqual(p2.validators[pub]["registered"], 7)
            self.assertEqual(p2.rewards.get(pub), 12345)
            self.assertEqual(p2.finalized.get(50), bh)
            self.assertEqual(len(p2.validators), 1)  # no ghost entries

    def test_reload_with_finalized_checkpoints(self):
        """A node with finalized checkpoints must reload its chain:
        replay extensions are not reorgs, so the finality guard must
        not reject them (regression — node bricked at height 0)."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            chain = Blockchain(constants.REGTEST, d, autoload=False)
            p = pos.PosDB(constants.REGTEST, chain, d)
            chain.posdb = p
            chain.on_block_connected = (
                lambda b, e, l, _txo=None: p.apply_block(b, e.height, l))
            chain.on_block_disconnected = (
                lambda e: p.unapply_block(e))
            chain.finality_guard = (
                lambda f: p.is_reorg_safe(f.height))
            key = WalletKey(11)
            for _ in range(15):
                b = miner.create_block_template(
                    chain, None, key.script_p2pkh)
                assert miner.mine_block(b, constants.REGTEST.pow_limit_bits)
                chain.add_block(b, store=True)
            e10 = chain.get_block_index(10)
            p.finalized[10] = e10.hash
            p._save()
            self.assertEqual(chain.height, 15)

            # reload like Node does: wire hooks, then chain.load()
            chain2 = Blockchain(constants.REGTEST, d, autoload=False)
            p2 = pos.PosDB(constants.REGTEST, chain2, d)
            chain2.posdb = p2
            chain2.on_block_connected = (
                lambda b, e, l, _txo=None: p2.apply_block(b, e.height, l))
            chain2.on_block_disconnected = (
                lambda e: p2.unapply_block(e))
            chain2.finality_guard = (
                lambda f: p2.is_reorg_safe(f.height))
            chain2.load()
            self.assertEqual(chain2.height, 15)
            self.assertEqual(p2.finalized.get(10), e10.hash)


class TestPQAttestations(PosFixture):
    """Hybrid (secp256k1 + ML-DSA-65) validator votes + PQ key binding."""

    @classmethod
    def setUpClass(cls):
        if not pqc.pq_available():
            raise unittest.SkipTest("pqcrypto not installed")

    def _bind_pq_direct(self, key, pq_pk):
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        v = self.pos.validators.get(pub)
        assert v is not None
        v["pq"] = {"alg": pqc.ALG_ML_DSA_65, "pk": pq_pk}
        return pub

    def _pq_vote(self, key, pq_sk, pq_pk, height, block_hash):
        return pos.make_vote_pq(key.priv, pq_sk, pq_pk,
                                self.chain.params, height, block_hash)

    def test_register_pq_payload_roundtrip(self):
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        pq_pk, _ = pqc.pq_keygen()
        enc = pos.encode_register_pq(pub, pq_pk)
        op, arg = pos.parse_payload(enc)
        self.assertEqual(op, pos.OP_REGISTER_PQ)
        rpub, alg, rpk = pos.parse_register_pq(arg)
        self.assertEqual(rpub, pub)
        self.assertEqual(alg, pqc.ALG_ML_DSA_65)
        self.assertEqual(rpk, pq_pk)

    def test_register_pq_bound_via_block(self):
        """OP_REGISTER_PQ in a mined tx binds the PQ key to the validator."""
        pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
        pq_pk, _ = pqc.pq_keygen()
        coins = mature_coinbases(self.chain, self.funder.script_p2pkh)
        (coin_key, coin), = coins[:1]
        tx = sign_tx(coin_key[0], coin_key[1], [
            (script.script_op_return(
                pos.encode_register_pq(pub, pq_pk)), 0),
            (script.script_p2pkh(self.funder.pubkey_hash),
             coin.txout.value - FEE),
        ], self.funder)
        self._mine_block_txs([tx], FEE)
        v = self.pos.validators[pub]
        self.assertEqual(v["pq"]["pk"], pq_pk)
        self.assertEqual(v["pq"]["alg"], pqc.ALG_ML_DSA_65)

    def test_pq_vote_accepted(self):
        pq_pk, pq_sk = pqc.pq_keygen()
        self._bind_pq_direct(self.val, pq_pk)
        e = self.chain.get_block_index(100)
        raw = self._pq_vote(self.val, pq_sk, pq_pk, 100, e.hash)
        self.assertTrue(pos.verify_vote_pq(self.chain.params, raw))
        res = self.pos.add_vote(raw)
        self.assertTrue(res["accepted"], res)
        self.assertEqual(res["height"], 100)

    def test_pq_vote_unbound_key_rejected(self):
        pq_pk, pq_sk = pqc.pq_keygen()
        # validator has NO pq binding
        e = self.chain.get_block_index(100)
        raw = self._pq_vote(self.val, pq_sk, pq_pk, 100, e.hash)
        res = self.pos.add_vote(raw)
        self.assertFalse(res["accepted"])
        self.assertIn("bound", res["reason"])

    def test_pq_vote_wrong_pq_key_rejected(self):
        pq_pk, pq_sk = pqc.pq_keygen()
        other_pk, _ = pqc.pq_keygen()
        self._bind_pq_direct(self.val, other_pk)   # bound to other_pk
        e = self.chain.get_block_index(100)
        raw = self._pq_vote(self.val, pq_sk, pq_pk, 100, e.hash)
        res = self.pos.add_vote(raw)
        self.assertFalse(res["accepted"])

    def test_pq_vote_bad_signature_rejected(self):
        pq_pk, pq_sk = pqc.pq_keygen()
        self._bind_pq_direct(self.val, pq_pk)
        e = self.chain.get_block_index(100)
        raw = bytearray(self._pq_vote(self.val, pq_sk, pq_pk,
                                      100, e.hash))
        raw[-1] ^= 0xFF
        res = self.pos.add_vote(bytes(raw))
        self.assertFalse(res["accepted"])

    def test_pq_vote_persistence_roundtrip(self):
        """PQ binding survives PosDB save/load."""
        import tempfile
        pq_pk, _ = pqc.pq_keygen()
        self._bind_pq_direct(self.val, pq_pk)
        with tempfile.TemporaryDirectory() as d:
            p = pos.PosDB(constants.REGTEST, self.chain, d)
            p.validators = self.pos.validators
            p._save()
            p2 = pos.PosDB(constants.REGTEST, self.chain, d)
            pub = crypto.serialize_pubkey(self.val.pubkey_point, True)
            self.assertEqual(
                p2.validators[pub]["pq"]["pk"], pq_pk)

    def test_require_pq_rejects_classical_vote(self):
        """pos_require_pq=True (mainnet/testnet): ECDSA-only votes dead."""
        old = self.pos.params
        self.pos.params = replace(old, pos_require_pq=True)
        try:
            e = self.chain.get_block_index(100)
            raw = pos.make_vote(self.val.priv, self.chain.params,
                                100, e.hash)
            res = self.pos.add_vote(raw)
            self.assertFalse(res["accepted"])
            self.assertIn("PQ", res["reason"])
            # PQ vote still accepted under the same flag
            pq_pk, pq_sk = pqc.pq_keygen()
            self._bind_pq_direct(self.val, pq_pk)
            raw2 = self._pq_vote(self.val, pq_sk, pq_pk, 100, e.hash)
            res2 = self.pos.add_vote(raw2)
            self.assertTrue(res2["accepted"], res2)
        finally:
            self.pos.params = old


if __name__ == "__main__":
    unittest.main()
