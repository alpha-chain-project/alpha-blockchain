"""Reorg / UTXO-set integrity tests.

Covers the intra-block-spend disconnect bug: outputs created and spent
within the same block must NOT be resurrected as phantom UTXOs when the
block is disconnected during a reorg.
"""

import unittest
from dataclasses import replace

from alpha import constants, crypto, miner, script, utils
from alpha.block import Block, BlockHeader
from alpha.blockchain import Blockchain
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.wallet import WalletKey


def fresh_chain():
    return Blockchain(constants.REGTEST)


def spend_tx(prev_txid, vout, value, dest_key, spend_key):
    """Legacy P2PKH spend -> dest_key's P2PKH script, signed by spend_key."""
    tx = Transaction(version=2)
    tx.vin = [TxIn(OutPoint(prev_txid, vout), sequence=0xFFFFFFFD)]
    tx.vout = [TxOut(value - 1000, dest_key.script_p2pkh)]
    sh = tx.signature_hash(spend_key.script_p2pkh, 0, 1)
    sig = crypto.ecdsa_sign_der(sh, spend_key.priv) + b"\x01"
    tx.vin[0].script_sig = script.push_data(sig) + script.push_data(
        spend_key.pubkey)
    return tx


def mature_coinbase(chain):
    cands = [(k, c) for k, c in chain.utxo.items()
             if c.is_coinbase and chain.height - c.height >= 100]
    assert cands, "no mature coinbase"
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


def mine_on(chain, entry, key):
    """Mine a block on an arbitrary index entry (side-branch capable)."""
    height = entry.height + 1
    cb = miner.create_coinbase(
        height, chain.params, key.script_p2pkh, 0,
        extra_data=b"/Alpha/" + (0).to_bytes(4, "little"),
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


class TestReorgUTXO(unittest.TestCase):
    def setUp(self):
        self.chain = fresh_chain()
        self.key = WalletKey(1234)
        for _ in range(101):
            b = miner.create_block_template(
                self.chain, None, self.key.script_p2pkh)
            assert miner.mine_block(b, self.chain.params.pow_limit_bits)
            self.chain.add_block(b)

    def _intrablock_pair(self):
        """Return (tx1, tx2, spent_key): tx2 spends tx1's output same-block."""
        (prev_txid, prev_vout), coin = mature_coinbase(self.chain)
        value = coin.txout.value
        dest = WalletKey(777)
        tx1 = spend_tx(prev_txid, prev_vout, value, dest, self.key)
        tx2 = spend_tx(tx1.txid(), 0, tx1.vout[0].value, self.key, dest)
        return tx1, tx2, (prev_txid, prev_vout)

    def _block_with(self, txs):
        b = miner.create_block_template(self.chain, None,
                                        self.key.script_p2pkh)
        b.txs.extend(txs)
        refee_block(self.chain, b, self.key)
        b.compute_merkle()
        assert miner.mine_block(b, self.chain.params.pow_limit_bits)
        return b

    def test_intrablock_spend_disconnect_no_phantom(self):
        """After disconnecting a block with an intra-block spend, the
        intermediate output must NOT reappear in the UTXO set."""
        chain = self.chain
        tx1, tx2, spent_key = self._intrablock_pair()
        tx1id = tx1.txid()

        b1 = self._block_with([tx1, tx2])
        chain.add_block(b1)
        self.assertEqual(chain.height, 102)
        # intermediate output spent intra-block -> absent
        self.assertNotIn((tx1id, 0), chain.utxo)

        entry = chain.active[-1]
        chain._disconnect(entry)
        # the intermediate output must NOT be resurrected
        self.assertNotIn((tx1id, 0), chain.utxo,
                         "phantom intra-block UTXO resurrected!")
        # b1's coinbase output also gone
        self.assertNotIn((b1.txs[0].txid(), 0), chain.utxo)
        # the mature coinbase we spent IS restored
        self.assertIn(spent_key, chain.utxo)
        # reconnect restores the same state
        chain._connect(entry)
        self.assertEqual(chain.height, 102)
        self.assertNotIn((tx1id, 0), chain.utxo)

    def test_no_phantom_after_real_reorg(self):
        """Drive an actual reorg: connect branch A (intra-block spend),
        then a heavier branch B, verify no phantom UTXOs remain."""
        chain = self.chain
        tx1, tx2, spent_key = self._intrablock_pair()
        tx1id = tx1.txid()

        bA = self._block_with([tx1, tx2])
        chain.add_block(bA)

        # branch B: two blocks on the same parent -> heavier chainwork
        # (regtest trivial diff => equal work per block; two blocks beat one)
        fork_entry = chain.index[chain.active[-2].hash]   # height 101
        blkB1 = mine_on(chain, fork_entry, self.key)      # height 102, equal work
        # equal work does NOT reorg, so bA is still the tip; blkB1 is a side branch
        self.assertEqual(chain.tip.hash, bA.hash())
        blkB2 = mine_on(chain, chain.index[blkB1.hash()], self.key)  # height 103
        # now branch B (fork+2) outweighs branch A (fork+bA) -> real reorg
        self.assertNotEqual(chain.tip.hash, bA.hash())
        self.assertEqual(chain.tip.hash, blkB2.hash())
        # the intra-block intermediate output is gone everywhere
        self.assertNotIn((tx1id, 0), chain.utxo)
        # the coinbase output we spent on bA is unspent again on the new tip
        self.assertIn(spent_key, chain.utxo)


class TestEmissionCap(unittest.TestCase):
    def test_subsidy_truncation(self):
        p = replace(constants.REGTEST, last_issuance_height=1000)
        c = Blockchain(p)
        self.assertGreater(c.subsidy(999), 0)
        self.assertEqual(c.subsidy(1000), 0)
        self.assertEqual(c.subsidy(5000), 0)

    def test_supply_cap_assertion(self):
        c = fresh_chain()
        self.assertEqual(c._issued, constants.REGTEST.initial_subsidy)
        key = WalletKey(5)
        for _ in range(3):
            b = miner.create_block_template(c, None, key.script_p2pkh)
            assert miner.mine_block(b, c.params.pow_limit_bits)
            c.add_block(b)
        self.assertEqual(c._issued,
                         constants.REGTEST.initial_subsidy * 4)


if __name__ == "__main__":
    unittest.main()
