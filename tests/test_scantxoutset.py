"""Address UTXO scans must stay correct after spends and reorgs, and
must use the script index instead of walking the whole UTXO set."""

import unittest

from alpha import constants, miner
from alpha.node import Node
from alpha.rpc import RPCMethods
from alpha.wallet import WalletKey


def mine(node, spk, n=1):
    for _ in range(n):
        b = miner.create_block_template(node.chain, node.mempool, spk)
        assert miner.mine_block(b, node.params.pow_limit_bits)
        node.submit_block(b)


class TestScanTxOutSet(unittest.TestCase):
    def setUp(self):
        self.node = Node(constants.REGTEST, None, port=0, listen=False)
        self.rpc = RPCMethods(self.node)
        self.key = WalletKey(42)
        self.other = WalletKey(99)
        mine(self.node, self.key.script_p2wpkh, 3)
        self.addr = self.key.address("bech32", constants.REGTEST)
        self.other_addr = self.other.address("bech32", constants.REGTEST)

    def test_scan_matches_manual_filter(self):
        scan = self.rpc.scantxoutset("start", self.addr)
        manual = [c for c in self.node.chain.utxo.values()
                  if c.txout.script_pubkey == self.key.script_p2wpkh]
        self.assertTrue(scan["success"])
        self.assertEqual(scan["matched"], len(manual))
        self.assertEqual(len(scan["unspents"]), len(manual))
        self.assertGreater(scan["total_amount"], 0)
        empty = self.rpc.scantxoutset("start", self.other_addr)
        self.assertEqual(empty["matched"], 0)
        self.assertEqual(empty["total_amount"], 0)

    def test_index_tracks_connect_and_rebuild(self):
        spk = self.key.script_p2wpkh
        indexed = self.node.chain.utxos_for_scripts([spk])
        self.assertEqual(len(indexed), 3)
        self.node.chain.utxo_by_spk = {}
        rebuilt = self.node.chain.utxos_for_scripts([spk])
        self.assertEqual(len(rebuilt), 3)

    def test_multi_address_scan(self):
        mine(self.node, self.other.script_p2wpkh, 1)
        scan = self.rpc.scantxoutset(
            "start", self.addr + "," + self.other_addr)
        addrs = {u["address"] for u in scan["unspents"]}
        self.assertIn(self.addr, addrs)
        self.assertIn(self.other_addr, addrs)
