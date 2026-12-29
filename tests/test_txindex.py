"""TxIndex spend-side value tests — direction=-1 rows must record the
actual spent amount (via utxo_txout_lookup), not 0."""

import unittest
from types import SimpleNamespace

from alpha import constants, script
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.txindex import TxIndex
from alpha.utils import sha256d


def _block(txs, ts=1_700_000_000):
    return SimpleNamespace(txs=txs,
                           header=SimpleNamespace(timestamp=ts))


def _addr_spk(seed: int) -> bytes:
    return script.script_p2pkh(bytes([seed]) * 20)


class TestTxIndexSpendValue(unittest.TestCase):
    def setUp(self):
        self.idx = TxIndex(constants.REGTEST)   # :memory:

    def test_spend_row_records_value(self):
        pkh = bytes(range(20))
        spk = script.script_p2pkh(pkh)
        prev_txid = sha256d(b"prev")
        spend = Transaction(
            vin=[TxIn(OutPoint(prev_txid, 0), script_sig=b"\x00")],
            vout=[TxOut(4000, _addr_spk(7))])
        # coinbase-style first tx keeps it realistic but isn't required
        block = _block([spend])
        txout_lookup = lambda key: (
            TxOut(5000, spk) if key == (prev_txid, 0) else None)
        self.idx.apply_block(block, 10, lookup=None,
                             txout_lookup=txout_lookup)
        hist = self.idx.history(script.extract_destination(
            spk, constants.REGTEST), 100)
        spends = [h for h in hist if h["direction"] == -1]
        self.assertEqual(len(spends), 1)
        self.assertEqual(spends[0]["value"], 5000)

    def test_script_only_lookup_keeps_zero_value(self):
        """Back-compat: plain script lookup still indexes spends with
        value=0 (old blocks / callers without txout access)."""
        pkh = bytes(range(20))
        spk = script.script_p2pkh(pkh)
        prev_txid = sha256d(b"prev2")
        spend = Transaction(
            vin=[TxIn(OutPoint(prev_txid, 0), script_sig=b"\x00")],
            vout=[TxOut(4000, _addr_spk(9))])
        script_lookup = lambda key: spk if key == (prev_txid, 0) else None
        self.idx.apply_block(_block([spend]), 11, lookup=script_lookup)
        hist = self.idx.history(script.extract_destination(
            spk, constants.REGTEST), 100)
        spends = [h for h in hist if h["direction"] == -1]
        self.assertEqual(len(spends), 1)
        self.assertEqual(spends[0]["value"], 0)

    def test_unapply_removes_spend_rows(self):
        pkh = bytes(range(20))
        spk = script.script_p2pkh(pkh)
        prev_txid = sha256d(b"prev3")
        spend = Transaction(
            vin=[TxIn(OutPoint(prev_txid, 0), script_sig=b"\x00")],
            vout=[TxOut(4000, _addr_spk(3))])
        txout_lookup = lambda key: TxOut(5000, spk)
        self.idx.apply_block(_block([spend]), 12, lookup=None,
                             txout_lookup=txout_lookup)
        self.idx.unapply_block(12)
        hist = self.idx.history(script.extract_destination(
            spk, constants.REGTEST), 100)
        self.assertEqual([h for h in hist if h["direction"] == -1], [])


if __name__ == "__main__":
    unittest.main()
