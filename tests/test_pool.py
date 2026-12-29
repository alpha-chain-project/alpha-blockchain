"""Mining pool security tests (alpha/pool.py + rpc submitwork).

Covers: pro-rata share splits, journal-based reorg reversal of pool
credits, and share restoration after disconnect.
"""

import unittest

from alpha import constants
from alpha.pool import Pool


class _FakeNode:
    """Minimal node stub — Pool only touches .chain/.wallet on payouts,
    which these tests never reach."""
    pass


class TestPoolAccounting(unittest.TestCase):
    def setUp(self):
        self.pool = Pool(_FakeNode())

    def test_pro_rata_split_and_journal(self):
        self.pool.add_share("minerA")
        self.pool.add_share("minerA")
        self.pool.add_share("minerB")
        payout = self.pool.on_block(100, 300_000)
        # 2:1 split -> 200k / 100k
        self.assertEqual(payout["minerA"], 200_000)
        self.assertEqual(payout["minerB"], 100_000)
        self.assertEqual(sum(payout.values()), 300_000)
        # credits recorded with maturity vest
        self.assertEqual(self.pool.credits["minerA"][0]["vest"],
                         100 + constants.COINBASE_MATURITY)
        # round reset + journal kept for reorg reversal
        self.assertEqual(self.pool.round_shares, {})
        self.assertIn(100, self.pool.journal)

    def test_unapply_reverses_credits_and_restores_shares(self):
        self.pool.add_share("minerA")
        self.pool.add_share("minerB")
        self.pool.on_block(100, 200_000)
        self.assertEqual(self.pool.credits["minerA"][0]["sats"], 100_000)

        self.pool.unapply_block(100)
        # credits gone
        self.assertEqual(self.pool.credits, {})
        # shares restored so the round can pay out again
        self.assertEqual(self.pool.round_shares,
                         {"minerA": 1, "minerB": 1})
        self.assertNotIn(100, self.pool.journal)

    def test_unapply_unknown_height_noop(self):
        self.pool.unapply_block(999)          # must not raise
        self.assertEqual(self.pool.credits, {})

    def test_reorg_then_new_block_pays_once(self):
        """Block at h pays, gets disconnected, new block at same height
        pays again — total paid equals exactly one reward per connect."""
        self.pool.add_share("minerA")
        self.pool.on_block(100, 100_000)
        self.pool.unapply_block(100)           # reorg
        self.pool.on_block(100, 100_000)       # new block same height
        self.assertEqual(self.pool.credits["minerA"][0]["sats"], 100_000)
        self.assertEqual(len(self.pool.credits["minerA"]), 1)


class _Tx:
    def __init__(self, txid):
        self._txid = txid

    def txid_hex(self):
        return self._txid


class _Wallet:
    def __init__(self, locked=False):
        self.encrypted = locked
        self.locked = locked
        self.payments = []

    def is_encrypted(self):
        return self.encrypted

    def is_locked(self):
        return self.locked

    def unlock(self, passphrase, timeout):
        if passphrase != "ok":
            raise ValueError("bad passphrase")
        self.locked = False

    def lock(self):
        self.locked = True

    def create_transaction(self, chain, outputs, fee_rate=1, change_address=None):
        if self.locked:
            raise RuntimeError("wallet is locked")
        self.payments.append((outputs, change_address))
        return _Tx("ab" * 32)


class _Chain:
    def __init__(self, height):
        self.height = height


class _PayNode:
    def __init__(self, locked=False, height=300):
        self.wallet = _Wallet(locked=locked)
        self.chain = _Chain(height)
        self.submitted = []
        self.params = type("P", (), {"bech32_hrp": "alpha"})()

    def submit_tx(self, tx):
        self.submitted.append(tx.txid_hex())
        return 1


class TestPoolPayouts(unittest.TestCase):
    def test_batches_matured_credits_per_miner(self):
        node = _PayNode(height=300)
        pool = Pool(node)
        pool.payout = "pooladdr"
        pool.credits = {
            "minerA": [
                {"sats": 100_000, "vest": 200},
                {"sats": 50_000, "vest": 250},
                {"sats": 10_000, "vest": 400},
            ]
        }
        sent = pool.due_payouts(node.chain)
        self.assertEqual(len(sent), 1)
        self.assertEqual(node.wallet.payments[0][0], [("minerA", 150_000)])
        self.assertEqual(pool.credits["minerA"], [{"sats": 10_000, "vest": 400}])
        self.assertEqual(pool.paid_total, 150_000)

    def test_pays_every_miner_in_one_transaction(self):
        node = _PayNode(height=300)
        pool = Pool(node)
        pool.payout = "pooladdr"
        pool.credits = {
            "minerA": [{"sats": 100_000, "vest": 200}],
            "minerB": [{"sats": 40_000, "vest": 200}],
        }
        sent = pool.due_payouts(node.chain)
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(node.submitted), 1)
        self.assertCountEqual(
            node.wallet.payments[0][0],
            [("minerA", 100_000), ("minerB", 40_000)])
        self.assertEqual(pool.credits, {})
        self.assertEqual(pool.paid_total, 140_000)
        self.assertEqual(pool.payouts[0]["txid"], pool.payouts[1]["txid"])

    def test_locked_wallet_keeps_credits(self):
        node = _PayNode(locked=True, height=300)
        pool = Pool(node)
        pool.credits = {"minerA": [{"sats": 100_000, "vest": 200}]}
        sent = pool.due_payouts(node.chain)
        self.assertEqual(sent, [])
        self.assertEqual(pool.credits["minerA"][0]["sats"], 100_000)
        self.assertEqual(pool.paid_total, 0)
        self.assertEqual(pool.last_payout_error, "wallet locked")
        self.assertTrue(pool.info()["wallet_locked"])
        self.assertFalse(pool.info()["payout_ready"])

    def test_dust_credits_accumulate(self):
        node = _PayNode(height=300)
        pool = Pool(node)
        pool.credits = {"minerA": [{"sats": 200, "vest": 200}]}
        sent = pool.due_payouts(node.chain)
        self.assertEqual(sent, [])
        self.assertEqual(pool.credits["minerA"][0]["sats"], 200)
        self.assertEqual(pool.paid_total, 0)


if __name__ == "__main__":
    unittest.main()
