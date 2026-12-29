"""Six-month miner lock: coinbase shape, early-spend rejection, payouts."""

import unittest
from dataclasses import replace

from alpha import constants, miner, minerlock, script
from alpha.blockchain import ChainError
from alpha.mempool import Mempool, MempoolError
from alpha.node import Node
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import WalletKey


def locked_params(**kwargs):
    base = dict(miner_lock_activation_height=1, miner_lock_blocks=120)
    base.update(kwargs)
    return replace(constants.REGTEST, **base)


def mine(node, spk, n=1):
    for _ in range(n):
        block = miner.create_block_template(node.chain, node.mempool, spk)
        assert miner.mine_block(block, node.params.pow_limit_bits)
        node.submit_block(block)


class TestMinerLock(unittest.TestCase):
    def setUp(self):
        self.params = locked_params()
        self.node = Node(self.params, None, port=0, listen=False)
        self.key = WalletKey(4242)
        self.spk = self.key.script_p2wpkh

    def test_lock_script_round_trip(self):
        spk = minerlock.lock_spk(500, self.key.pubkey_hash)
        self.assertEqual(minerlock.parse_lock_spk(spk),
                         (500, self.key.pubkey_hash))
        self.assertIsNone(minerlock.parse_lock_spk(self.spk))

    def test_new_coinbase_is_locked_and_validator_share_is_not(self):
        mine(self.node, self.spk)
        coinbase = self.node.chain.get_block(self.node.chain.tip.hash).txs[0]
        parsed = minerlock.parse_lock_spk(coinbase.vout[0].script_pubkey)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], 1 + 120)
        self.assertEqual(parsed[1], self.key.pubkey_hash)
        self.assertTrue(minerlock.is_custody_spk(coinbase.vout[0].script_pubkey))
        pool_outs = [o for o in coinbase.vout
                     if o.script_pubkey == self.params.validator_pool_spk]
        self.assertEqual(len(pool_outs), 1)
        self.assertIsNone(minerlock.parse_lock_spk(pool_outs[0].script_pubkey))

    def test_unlocked_coinbase_is_rejected_after_activation(self):
        block = miner.create_block_template(self.node.chain, None, self.spk)
        # Rebuild an unlocked reward and expect consensus to reject it.
        bad = miner.create_coinbase(
            1, replace(self.params, miner_lock_activation_height=0),
            self.spk, 0)
        block.txs[0] = bad
        block.compute_merkle()
        self.assertTrue(miner.mine_block(block, self.params.pow_limit_bits))
        with self.assertRaises(ChainError):
            self.node.chain.add_block(block)

    def test_locked_coin_cannot_enter_mempool_early(self):
        mine(self.node, self.spk, 101)
        tip = self.node.chain.height
        locked = None
        for (txid, n), coin in self.node.chain.utxo.items():
            if minerlock.parse_lock_spk(coin.txout.script_pubkey):
                locked = (txid, n, coin)
                break
        self.assertIsNotNone(locked)
        txid, n, coin = locked
        spend = Transaction(
            version=2,
            vin=[TxIn(OutPoint(txid, n), sequence=0xFFFFFFFE)],
            vout=[TxOut(coin.txout.value - 2000, self.spk)],
            locktime=tip,
        )
        with self.assertRaises(MempoolError):
            self.node.mempool.accept(spend)

    def test_wallet_skips_locked_coin_and_can_spend_after_unlock(self):
        self.node.wallet.keys = [self.key]
        mine(self.node, self.spk, 101)
        self.assertEqual(self.node.wallet.list_unspent(self.node.chain), [])
        mine(self.node, self.spk, 30)
        unspent = self.node.wallet.list_unspent(self.node.chain)
        self.assertTrue(unspent)
        # First spend of a mining reward stays in custody for the same key.
        tx = self.node.wallet.create_transaction(
            self.node.chain, [(self.key.address("bech32", self.params), 1000)])
        self.assertTrue(minerlock.is_custody_spk(tx.vout[0].script_pubkey))
        self.node.mempool.accept(tx)

    def test_bought_coins_stay_spendable(self):
        self.node.wallet.keys = [self.key]
        mine(self.node, self.spk, 101)
        # A normal payment output is not a miner lock.
        ordinary = self.spk
        self.assertIsNone(minerlock.parse_lock_spk(ordinary))
        mine(self.node, self.spk, 30)
        other = WalletKey(4545)
        paid = self.node.wallet.create_transaction(
            self.node.chain, [(other.script_p2wpkh, 5000)])
        self.assertIsNotNone(minerlock.parse_lock_spk(paid.vout[0].script_pubkey))
        self.assertFalse(minerlock.is_custody_spk(paid.vout[0].script_pubkey))
        self.node.submit_tx(paid)
        mine(self.node, self.spk, 140)
        self.node.wallet.keys = [other]
        released = self.node.wallet.list_unspent(self.node.chain)
        self.assertTrue(released)
        ordinary_tx = self.node.wallet.create_transaction(
            self.node.chain, [(other.script_p2wpkh, 1000)])
        self.assertIsNone(minerlock.parse_lock_spk(
            ordinary_tx.vout[0].script_pubkey))
        self.node.submit_tx(ordinary_tx)

    def test_pool_payout_outputs_must_be_locked(self):
        params = self.params
        unlock = minerlock.unlock_height(5, params)
        good = Transaction(
            version=1,
            vin=[TxIn(OutPoint(b"\x11" * 32, 0))],
            vout=[
                TxOut(1000, minerlock.lock_spk(unlock, self.key.pubkey_hash)),
                TxOut(0, script.script_op_return(minerlock.payout_payload(unlock))),
            ],
        )
        minerlock.check_payout(params, 5, good)
        bad = Transaction(
            version=1,
            vin=[TxIn(OutPoint(b"\x11" * 32, 0))],
            vout=[
                TxOut(1000, self.spk),
                TxOut(0, script.script_op_return(minerlock.payout_payload(unlock))),
            ],
        )
        with self.assertRaises(ValueError):
            minerlock.check_payout(params, 5, bad)

    def test_unmarked_custody_spend_cannot_pay_ordinary_coins(self):
        mine(self.node, self.spk, 101)
        mine(self.node, self.spk, 30)
        custody = None
        for (txid, n), coin in self.node.chain.utxo.items():
            if minerlock.is_custody_spk(coin.txout.script_pubkey):
                custody = (txid, n, coin)
                break
        self.assertIsNotNone(custody)
        txid, n, coin = custody
        other = WalletKey(4343)
        payout = Transaction(
            version=2,
            vin=[TxIn(OutPoint(txid, n), sequence=0xFFFFFFFE)],
            vout=[TxOut(coin.txout.value - 2000, other.script_p2wpkh)],
            locktime=self.node.chain.height,
        )
        with self.assertRaises(ValueError):
            minerlock.check_payout(
                self.params, self.node.chain.height + 1, payout, [coin])
        from alpha.wallet import Wallet
        Wallet.sign_input(payout, 0, coin.txout.script_pubkey,
                          coin.txout.value, self.key)
        with self.assertRaises(MempoolError):
            self.node.mempool.accept(payout)

    def test_locked_scan_groups_batches_by_unlock_height(self):
        from alpha.rpc import RPCMethods
        mine(self.node, self.spk, 2)
        rpc = RPCMethods(self.node)
        addr = self.key.address("bech32", self.params)
        scan = rpc.scanlocked(addr)
        self.assertEqual(scan["period"], "6-month locking period")
        self.assertEqual(len(scan["batches"]), 2)
        self.assertEqual(scan["batches"][0]["unlock_height"], 1 + 120)
        self.assertEqual(scan["batches"][1]["unlock_height"], 2 + 120)
        self.assertGreater(scan["batches"][0]["blocks_remaining"], 0)
        self.assertGreater(scan["locked_amount"], 0)

    def test_quantum_payout_locks_and_unlocks_for_address_scan(self):
        from alpha import pqc, script as sc
        from alpha.rpc import RPCMethods
        if not pqc.pq_available():
            self.skipTest("pqcrypto not installed")
        pq_pk, _pq_sk = pqc.pq_keygen()
        spk = sc.script_p2pq(pq_pk, secp_pubkey=self.key.pubkey)
        self.assertIsNotNone(minerlock.owner_from_payout_script(spk))
        locked = minerlock.reward_spk(self.params, 1, spk)
        self.assertTrue(minerlock.is_custody_spk(locked))
        self.assertEqual(minerlock.parse_quantum_lock(locked)[1],
                         minerlock.owner_from_payout_script(spk))
        mine(self.node, spk, 1)
        coinbase = self.node.chain.get_block(self.node.chain.tip.hash).txs[0]
        self.assertTrue(minerlock.is_custody_spk(coinbase.vout[0].script_pubkey))
        addr = sc.extract_destination(spk, self.params)
        rpc = RPCMethods(self.node)
        before = rpc.scantxoutset("start", addr)
        self.assertEqual(before["matched"], 0)
        locked_scan = rpc.scanlocked(addr)
        self.assertEqual(len(locked_scan["batches"]), 1)
        mine(self.node, self.spk, 130)
        after = rpc.scantxoutset("start", addr)
        self.assertGreaterEqual(after["matched"], 1)
        self.assertTrue(any(
            minerlock.parse_quantum_lock(bytes.fromhex(u["scriptPubKey"]))
            for u in after["unspents"]))
        other = rpc.scantxoutset("start", self.key.address("bech32", self.params))
        self.assertFalse(any(
            minerlock.parse_quantum_lock(bytes.fromhex(u["scriptPubKey"]))
            for u in other["unspents"]))

    def test_quantum_lock_rejects_empty_witness_and_spends_after_unlock(self):
        from alpha import pqc
        from alpha.rpc import RPCMethods
        from alpha.transaction import SIGHASH_ALL
        from alpha.utils import hash_to_hex
        if not pqc.pq_available():
            self.skipTest("pqcrypto not installed")
        pq_pk, pq_sk = pqc.pq_keygen()
        spk = script.script_p2pq(pq_pk, secp_pubkey=self.key.pubkey)
        mine(self.node, spk, 101)
        locked = None
        for (txid, n), coin in self.node.chain.utxo.items():
            if minerlock.parse_quantum_lock(coin.txout.script_pubkey):
                locked = (txid, n, coin)
                break
        self.assertIsNotNone(locked)
        txid, n, coin = locked
        early = Transaction(
            version=2,
            vin=[TxIn(OutPoint(txid, n), sequence=0xFFFFFFFE)],
            vout=[TxOut(coin.txout.value - 8000, self.spk)],
            locktime=self.node.chain.height,
        )
        with self.assertRaises(MempoolError):
            self.node.mempool.accept(early)
        mine(self.node, self.spk, 30)
        addr = script.extract_destination(spk, self.params)
        scan = RPCMethods(self.node).scantxoutset("start", addr)
        self.assertTrue(any(
            u["txid"] == hash_to_hex(txid)
            and minerlock.parse_quantum_lock(bytes.fromhex(u["scriptPubKey"]))
            for u in scan["unspents"]))
        unlock = minerlock.parse_lock_spk(coin.txout.script_pubkey)[0]
        pay_unlock = minerlock.unlock_height(self.node.chain.height + 1, self.params)
        bare = Transaction(
            version=2,
            vin=[TxIn(OutPoint(txid, n), sequence=0xFFFFFFFE)],
            vout=[TxOut(coin.txout.value - 8000, minerlock.lock_spk(
                pay_unlock, self.key.pubkey_hash))],
            locktime=unlock,
        )
        with self.assertRaises(MempoolError):
            self.node.mempool.accept(bare)
        spend = Transaction(
            version=2,
            vin=[TxIn(OutPoint(txid, n), sequence=0xFFFFFFFE)],
            vout=[TxOut(coin.txout.value - 8000, minerlock.lock_spk(
                pay_unlock, self.key.pubkey_hash))],
            locktime=unlock,
        )
        sigh = spend.signature_hash_v1(
            0, [coin.txout.value], [coin.txout.script_pubkey], SIGHASH_ALL)
        spend.vin[0].witness = [
            pqc.hybrid_sign(self.key.priv, pq_sk, sigh),
            self.key.pubkey + pq_pk,
        ]
        self.node.mempool.accept(spend)

    def test_rule_off_leaves_coinbase_unlocked(self):
        node = Node(constants.REGTEST, None, port=0, listen=False)
        mine(node, self.spk)
        coinbase = node.chain.get_block(node.chain.tip.hash).txs[0]
        self.assertEqual(coinbase.vout[0].script_pubkey, self.spk)


if __name__ == "__main__":
    unittest.main()
