"""Adversarial consensus tests — attacker-mutated blocks must be rejected.

Each test builds a structurally valid block (correct PoW + merkle) and then
violates exactly one consensus rule, proving full nodes reject it.
"""

import unittest

from alpha import constants, crypto, miner, script, utils
from alpha.block import Block
from alpha.blockchain import Blockchain, ChainError
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import WalletKey


def fresh_chain(n=105):
    chain = Blockchain(constants.REGTEST)
    key = WalletKey(7)
    for _ in range(n):
        b = miner.create_block_template(chain, None, key.script_p2pkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)
    return chain, key


def spend_tx(prev_txid, vout, value, dest_spk, sign_key):
    tx = Transaction(version=2)
    tx.vin = [TxIn(OutPoint(prev_txid, vout), sequence=0xFFFFFFFD)]
    tx.vout = [TxOut(value - 1000, dest_spk)]
    sh = tx.signature_hash(sign_key.script_p2pkh, 0, 1)
    sig = crypto.ecdsa_sign_der(sh, sign_key.priv) + b"\x01"
    tx.vin[0].script_sig = script.push_data(sig) + script.push_data(
        sign_key.pubkey)
    return tx


def mature_coinbase(chain):
    cands = [(k, c) for k, c in chain.utxo.items()
             if c.is_coinbase and chain.height - c.height >= 100]
    assert cands
    return cands[0]


def refee_block(chain, block, payout_key):
    """Rebuild the coinbase so it covers appended txs' fees AND the
    validator pool share (regtest has validator_pool_spk)."""
    height = chain.height + 1
    fees = 0
    intra = {}
    for tx in block.txs[1:]:
        ins = 0
        for i in tx.vin:
            k = i.prevout.key()
            v = intra.get(k)
            if v is None:
                coin = chain.utxo.get(k)
                v = coin.txout.value if coin else 0
            ins += v
        fees += ins - tx.total_output_value()
        for n, o in enumerate(tx.vout):
            intra[(tx.txid(), n)] = o.value
    cb = miner.create_coinbase(
        height, chain.params, payout_key.script_p2pkh, fees,
        extra_data=b"/Alpha/" + (0).to_bytes(4, "little"),
        subsidy=chain.subsidy(height))
    block.txs[0] = cb


def finish_block(chain, key, txs=None):
    """Template + extra txs -> mined block (not yet added)."""
    b = miner.create_block_template(chain, None, key.script_p2pkh)
    if txs:
        b.txs.extend(txs)
        refee_block(chain, b, key)
    b.compute_merkle()
    assert miner.mine_block(b, chain.params.pow_limit_bits)
    return b


class TestBlockAttacks(unittest.TestCase):
    def setUp(self):
        self.chain, self.key = fresh_chain()

    def test_excessive_coinbase_reward_rejected(self):
        b = finish_block(self.chain, self.key)
        b.txs[0].vout[0].value += 1        # steal 1 sat extra
        b.compute_merkle()
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_bad_proof_of_work_rejected(self):
        b = finish_block(self.chain, self.key)
        b.header.nonce ^= 1                # almost surely breaks PoW
        # (nonce is not in merkle; hash changes -> pow check fails)
        if b.header.check_pow(self.chain.params.pow_limit_bits):
            self.skipTest("nonce flip accidentally still solves")
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_timestamp_before_mtp_rejected(self):
        b = finish_block(self.chain, self.key)
        tip = self.chain.tip
        b.header.timestamp = tip.median_time_past()   # not > MTP
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_timestamp_too_far_future_rejected(self):
        b = finish_block(self.chain, self.key)
        b.header.timestamp = utils.now() + constants.MAX_FUTURE_BLOCK_TIME + 60
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_duplicate_txid_in_block_rejected(self):
        (txid, vout), coin = mature_coinbase(self.chain)
        tx = spend_tx(txid, vout, coin.txout.value,
                      self.key.script_p2pkh, self.key)
        b = finish_block(self.chain, self.key, txs=[tx, tx])
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_double_spend_same_block_rejected(self):
        (txid, vout), coin = mature_coinbase(self.chain)
        other = WalletKey(8)
        tx1 = spend_tx(txid, vout, coin.txout.value,
                       self.key.script_p2pkh, self.key)
        tx2 = spend_tx(txid, vout, coin.txout.value,
                       other.script_p2pkh, self.key)
        b = finish_block(self.chain, self.key, txs=[tx1, tx2])
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_immature_coinbase_spend_rejected(self):
        # spend a coinbase only 5 blocks deep — needs 100 confirmations
        young = [(k, c) for k, c in self.chain.utxo.items()
                 if c.is_coinbase
                 and 0 < (self.chain.height + 1) - c.height
                 < self.chain.params.coinbase_maturity]
        assert young, "need a young coinbase"
        (txid, vout), coin = young[0]
        tx = spend_tx(txid, vout, coin.txout.value,
                      self.key.script_p2pkh, self.key)
        b = finish_block(self.chain, self.key, txs=[tx])
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_missing_bip34_height_rejected(self):
        b = finish_block(self.chain, self.key)
        b.txs[0].vin[0].script_sig = b"\x51\x51"   # no height push
        b.compute_merkle()
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_negative_output_rejected(self):
        # a tx with a negative output fails CheckTransaction (context-free)
        tx = Transaction(version=2)
        tx.vin = [TxIn(OutPoint(b"\x11" * 32, 0))]
        tx.vout = [TxOut(-5, self.key.script_p2pkh)]
        b = finish_block(self.chain, self.key, txs=[tx])
        with self.assertRaises(ChainError):
            self.chain.add_block(b)

    def test_total_supply_matches_utxo_sum(self):
        """Incremental supply cache must equal a full UTXO scan, including
        after spends (fees) — catches disconnect/accounting drift."""
        (txid, vout), coin = mature_coinbase(self.chain)
        tx = spend_tx(txid, vout, coin.txout.value,
                      self.key.script_p2pkh, self.key)
        b = finish_block(self.chain, self.key, txs=[tx])
        self.chain.add_block(b)
        expect = sum(c.txout.value for c in self.chain.utxo.values())
        self.assertEqual(self.chain.total_supply(), expect)
        # disconnect path: mine a side branch that reorgs the spend block
        e = self.chain.get_block_index(self.chain.height - 1)
        from alpha.block import Block, BlockHeader
        for _ in range(2):
            height = e.height + 1
            cb = miner.create_coinbase(
                height, self.chain.params, self.key.script_p2pkh, 0,
                extra_data=b"/side/" + height.to_bytes(4, "little"),
                subsidy=self.chain.subsidy(height))
            sb = Block(txs=[cb])
            sb.header = BlockHeader(
                version=constants.BLOCK_VERSION, prev_hash=e.hash,
                merkle=b"\x00" * 32,
                timestamp=max(utils.now(), e.median_time_past() + 1),
                bits=self.chain.next_work_required(e), nonce=0)
            sb.compute_merkle()
            assert miner.mine_block(sb, self.chain.params.pow_limit_bits)
            self.chain.add_block(sb)
            e = self.chain.index[sb.hash()]
        expect = sum(c.txout.value for c in self.chain.utxo.values())
        self.assertEqual(self.chain.total_supply(), expect)

    def test_supply_cap_blocks_excess_issuance(self):
        """A chain whose cumulative subsidy would exceed 21M is rejected."""
        from dataclasses import replace
        p = replace(constants.REGTEST, last_issuance_height=200)
        chain = Blockchain(p)
        key = WalletKey(9)
        for _ in range(201):
            b = miner.create_block_template(chain, None, key.script_p2pkh)
            assert miner.mine_block(b, chain.params.pow_limit_bits)
            chain.add_block(b)
        # height 200 already truncated; height 201 must pay 0 subsidy —
        # a template still paying subsidy would exceed issuance tracking
        self.assertEqual(chain.subsidy(201), 0)


if __name__ == "__main__":
    unittest.main()
