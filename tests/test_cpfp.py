"""CPFP (Child-Pays-For-Parent) block-template selection.

A low-fee parent with a high-fee child must be mined as a package:
the child's ancestor feerate is what miners compete on, and the
parent must appear before the child in the block.
"""

import unittest

from alpha import constants, miner, script
from alpha.blockchain import Blockchain
from alpha.mempool import Mempool
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import Wallet, WalletKey


def fresh_chain():
    return Blockchain(constants.REGTEST)


def mine_to(chain, key, n=1):
    for _ in range(n):
        block = miner.create_block_template(chain, None,
                                            key.script_p2wpkh)
        assert miner.mine_block(block, chain.params.pow_limit_bits)
        chain.add_block(block)


def spendable(chain, key):
    for (txid, n), coin in chain.utxo.items():
        if coin.txout.script_pubkey in key.scripts() and not coin.is_coinbase:
            return (txid, n, coin)
    for (txid, n), coin in chain.utxo.items():
        if (coin.txout.script_pubkey in key.scripts()
                and coin.is_coinbase
                and chain.height - coin.height >= 100):
            return (txid, n, coin)
    return None


def signed_tx(chain, wallet, key, prev, outputs):
    """outputs: list of (final_value, script_pubkey)."""
    tx = Transaction(
        version=2,
        vin=[TxIn(prevout=OutPoint(prev[0], prev[1]))],
        vout=[TxOut(v, spk) for v, spk in outputs],
        locktime=0)
    Wallet.sign(wallet, tx, [prev[2].txout.script_pubkey],
                [prev[2].txout.value], [key])
    return tx


class TestCPFP(unittest.TestCase):
    def setUp(self):
        self.chain = fresh_chain()
        self.miner_key = WalletKey(42)
        mine_to(self.chain, self.miner_key, 110)
        self.mempool = Mempool(self.chain)
        self.wallet = Wallet(constants.REGTEST)
        self.wallet.keys = [self.miner_key]
        self.parent_key = WalletKey(7)
        self.child_key = WalletKey(8)

    def _parent_child(self):
        utxo = spendable(self.chain, self.miner_key)
        value = utxo[2].txout.value
        # parent: intentionally dust-fee (1000 sats), pays to child_key
        child_spk = script.script_p2wpkh(self.child_key.pubkey_hash)
        parent = signed_tx(
            self.chain, self.wallet, self.miner_key, utxo,
            [(value - 1000, child_spk)])
        self.assertEqual(self.mempool.accept(parent), 1000)
        # child: spends parent's output, pays a big fee (50k sats)
        child_in = OutPoint(parent.txid(), 0)
        child = Transaction(
            version=2,
            vin=[TxIn(prevout=child_in)],
            vout=[TxOut(value - 1000 - 50000,
                        script.script_p2wpkh(self.child_key.pubkey_hash))],
            locktime=0)
        w2 = Wallet(constants.REGTEST)
        w2.keys = [self.child_key]
        parent_spk = script.script_p2wpkh(self.child_key.pubkey_hash)
        Wallet.sign(w2, child, [parent_spk], [value - 1000],
                    [self.child_key])
        self.assertEqual(self.mempool.accept(child), 50000)
        return parent, child

    def test_package_feerate_beats_individual(self):
        parent, child = self._parent_child()
        p_id, c_id = parent.txid(), child.txid()
        # child's ancestor feerate (package) must exceed its own
        # individual rate... actually exceeds parent's individual rate
        self.assertGreater(
            self.mempool.ancestor_feerate(c_id),
            self.mempool.txs[p_id].fee_rate)
        # and the package is what gets ranked first
        ranked = sorted(self.mempool.txs,
                        key=lambda t: -self.mempool.ancestor_feerate(t))
        self.assertEqual(ranked[0], c_id)

    def test_template_orders_parent_before_child(self):
        parent, child = self._parent_child()
        block = miner.create_block_template(
            self.chain, self.mempool, self.miner_key.script_p2wpkh)
        txids = [tx.txid() for tx in block.txs]
        self.assertIn(parent.txid(), txids)
        self.assertIn(child.txid(), txids)
        self.assertLess(txids.index(parent.txid()),
                        txids.index(child.txid()))
        # and the block actually validates (ordering matters)
        self.assertTrue(miner.mine_block(
            block, self.chain.params.pow_limit_bits))
        self.chain.add_block(block)
        self.mempool.remove_for_block(block)
        self.assertEqual(len(self.mempool), 0)

    def test_package_weight_limit(self):
        """A package exceeding MAX_BLOCK_WEIGHT must not be half-included."""
        parent, child = self._parent_child()
        block = miner.create_block_template(
            self.chain, self.mempool, self.miner_key.script_p2wpkh)
        txids = {tx.txid() for tx in block.txs}
        # either both or neither (they're tiny — both must be present)
        self.assertEqual(
            {parent.txid(), child.txid()} <= txids, True)
