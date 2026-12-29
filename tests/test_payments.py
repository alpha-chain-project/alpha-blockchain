"""Payments: merchant invoices — create, pay, status, reorg safety."""
import unittest

from alpha import constants, miner
from alpha.escrow import inv_create, inv_pay, parse_payload
from alpha.node import Node
from alpha.rpc import RPCMethods, RPCError
from alpha.wallet import WalletKey


def mine(node, spk, n=1):
    for _ in range(n):
        b = miner.create_block_template(node.chain, node.mempool, spk)
        assert miner.mine_block(b, node.params.pow_limit_bits)
        node.submit_block(b)


class TestInvoices(unittest.TestCase):
    def setUp(self):
        self.node = Node(constants.REGTEST, None, port=0, listen=False)
        self.merchant = WalletKey(111)
        self.payer = WalletKey(222)
        for _ in range(101):
            b = miner.create_block_template(
                self.node.chain, None, self.merchant.script_p2wpkh)
            assert miner.mine_block(b, constants.REGTEST.pow_limit_bits)
            self.node.chain.add_block(b)
        self.node.wallet.keys = [self.merchant, self.payer]
        self.m_addr = self.merchant.address("bech32", constants.REGTEST)
        self.p_addr = self.payer.address("bech32", constants.REGTEST)
        # fund payer
        self.node.wallet.send_to_address(
            self.node.chain, self.node.mempool, self.p_addr, 10 * 10**8)
        mine(self.node, self.merchant.script_p2wpkh, 1)

    def _op(self, payload, signer, pay=0):
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, payload, signer, None, pay)
        self.node.mempool.accept(tx)
        mine(self.node, self.merchant.script_p2wpkh, 1)
        return tx

    def test_invoice_lifecycle(self):
        node = self.node
        # merchant creates invoice for 2 ALPHA
        inv_tx = self._op(inv_create(2 * 10**8, "coffee"), self.m_addr)
        iid = inv_tx.txid()
        inv = node.escrow.invoices[iid]
        self.assertFalse(inv["paid"])
        # payer pays: OP_RETURN inv_pay + 2 ALPHA output to merchant
        pay_tx = self.node.wallet.create_token_op_tx(
            node.chain, inv_pay(iid), self.p_addr, self.m_addr,
            2 * 10**8)
        node.mempool.accept(pay_tx)
        mine(node, self.merchant.script_p2wpkh, 1)
        inv = node.escrow.invoices[iid]
        self.assertTrue(inv["paid"])
        self.assertIsNotNone(inv.get("pay_txid"))
        self.assertEqual(inv["pay_txid"], pay_tx.txid())

    def test_getinvoice_rpc(self):
        node = self.node
        inv_tx = self._op(inv_create(10**8, "test"), self.m_addr)
        m = RPCMethods(node)
        info = m.getinvoice(inv_tx.txid_hex())
        self.assertEqual(info["amount"], 1.0)
        self.assertEqual(info["label"], "test")
        self.assertFalse(info["paid"])
        self.assertEqual(info["merchant"], self.m_addr)
        with self.assertRaises(RPCError):
            m.getinvoice("00" * 32)

    def test_paymenturi_format(self):
        uri = RPCMethods.paymenturi(
            "ALPHAtest123", 12.5, "order #42", "thanks")
        self.assertTrue(uri.startswith("alpha:ALPHAtest123?amount=12.5"))
        self.assertIn("label=order", uri)
        self.assertIn("message=thanks", uri)

    def test_parse_payload_roundtrip(self):
        p = inv_create(5 * 10**8, "hello")
        parsed = parse_payload(p)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["k"], 3)
        self.assertEqual(parsed["op"], 1)
        self.assertEqual(parsed["amt"], 5 * 10**8)
        self.assertEqual(parsed["label"], "hello")


if __name__ == "__main__":
    unittest.main()
