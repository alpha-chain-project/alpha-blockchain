"""Market data: DEX fills + AMM swaps -> trade index + OHLCV."""
import unittest

from alpha import amm, constants, dex, miner, tokens
from alpha.node import Node
from alpha.wallet import WalletKey


def mine(node, spk, n=1):
    for _ in range(n):
        b = miner.create_block_template(node.chain, node.mempool, spk)
        assert miner.mine_block(b, node.params.pow_limit_bits)
        node.submit_block(b)


class TestMarketData(unittest.TestCase):
    def setUp(self):
        self.node = Node(constants.REGTEST, None, port=0, listen=False)
        self.key = WalletKey(777)
        self.key2 = WalletKey(888)
        for _ in range(101):
            b = miner.create_block_template(
                self.node.chain, None, self.key.script_p2wpkh)
            assert miner.mine_block(b, constants.REGTEST.pow_limit_bits)
            self.node.chain.add_block(b)
        self.node.wallet.keys = [self.key, self.key2]
        self.addr = self.key.address("bech32", constants.REGTEST)
        self.addr2 = self.key2.address("bech32", constants.REGTEST)
        # fund key2 so it can act as DEX buyer (needs ALPHA UTXOs)
        self.node.wallet.send_to_address(
            self.node.chain, self.node.mempool, self.addr2, 5 * 10**8)
        mine(self.node, self.key.script_p2wpkh, 1)
        # two tokens, both issued to key1
        self.t1 = self._issue("CoinA", 0, 1000)
        self.t2 = self._issue("CoinB", 0, 1000)

    def _issue(self, name, decimals, supply):
        payload = tokens.encode_issue(name, decimals, supply)
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, payload, self.addr, self.addr)
        self.node.mempool.accept(tx)
        mine(self.node, self.key.script_p2wpkh, 1)
        return tx.txid()

    def _op_tx(self, payload, from_addr, to_addr, pay=546):
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, payload, from_addr, to_addr, pay)
        self.node.mempool.accept(tx)
        mine(self.node, self.key.script_p2wpkh, 1)
        return tx

    def test_dex_fill_records_trade_and_candles(self):
        node = self.node
        # sell 100 CoinA at 1_000_000 alphasats/unit -> fill costs 1 ALPHA
        sell = self._op_tx(dex.encode_sell(self.t1, 100, 1_000_000),
                           self.addr, self.addr)
        self.assertEqual(len(node.market.iter_trades()), 0)  # sell: no trade
        # buyer (key2) fills — pays seller `need` alphasats in ALPHA
        need = 100 * 1_000_000
        fill = self._op_tx(dex.encode_fill(sell.txid()),
                           self.addr2, self.addr, pay=need)
        trades = node.market.iter_trades(limit=10)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t["source"], "dex")
        self.assertTrue(t["market"].endswith("/ALPHA"))
        self.assertEqual(t["base_amount"], 100)
        self.assertEqual(t["quote_amount"], need)
        mk = node.market.markets()
        self.assertEqual(len(mk), 1)
        self.assertEqual(mk[0]["trades"], 1)
        self.assertAlmostEqual(mk[0]["last_price"], need / 100)
        candles = node.market.candles(t["market"], 3600)
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["trades"], 1)
        self.assertEqual(candles[0]["base_volume"], 100)
        self.assertAlmostEqual(candles[0]["close"], need / 100)

    def test_amm_swap_records_trade(self):
        node = self.node
        ta, tb = sorted((self.t1, self.t2))
        pool_tx = self._op_tx(amm.encode_create(ta, tb, 30),
                              self.addr, self.addr)
        pid = pool_tx.txid()
        # seed liquidity: 500 A + 500 B
        self._op_tx(amm.encode_add(pid, 500, 500), self.addr, self.addr)
        n0 = sum(len(v) for v in node.market.by_height.values())
        # swap 100 of token_in=ta -> receive tb
        self._op_tx(amm.encode_swap(pid, ta, 100, 0),
                    self.addr, self.addr)
        trades = node.market.iter_trades(source="amm", limit=10)
        self.assertEqual(len(trades), 1)
        self.assertGreater(
            sum(len(v) for v in node.market.by_height.values()), n0)
        t = trades[0]
        self.assertEqual(t["source"], "amm")
        self.assertGreater(t["quote_amount"], 0)
        # normalized: base=ta side, quote=tb side
        self.assertEqual(t["token_in"],
                         __import__("alpha.utils", fromlist=["hash_to_hex"])
                         .hash_to_hex(ta))

    def test_unapply_removes_trades(self):
        node = self.node
        sell = self._op_tx(dex.encode_sell(self.t1, 10, 10**8),
                           self.addr, self.addr)
        self._op_tx(dex.encode_fill(sell.txid()),
                    self.addr2, self.addr, pay=10 * 10**8)
        self.assertEqual(len(node.market.iter_trades()), 1)
        # disconnect the fill block -> trade must vanish (reorg-safe)
        node.chain._disconnect(node.chain.tip)
        self.assertEqual(len(node.market.iter_trades()), 0)


if __name__ == "__main__":
    unittest.main()
