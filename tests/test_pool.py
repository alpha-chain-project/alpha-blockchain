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


if __name__ == "__main__":
    unittest.main()
