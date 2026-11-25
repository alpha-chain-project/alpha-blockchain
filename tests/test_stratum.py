"""Stratum authorization tests — mining.authorize must require the
stratum secret so public ports can't be farmed by anonymous miners."""

import json
import os
import tempfile
import unittest

from alpha import constants, stratum
from alpha.node import Node


class _FakeConn:
    def __init__(self):
        self.sent = []

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, n):
        return b""

    def settimeout(self, t):
        pass

    def close(self):
        pass


def _results(sess):
    out = []
    for chunk in sess.conn.sent:
        for line in chunk.decode().splitlines():
            if line.strip():
                m = json.loads(line)
                if isinstance(m, dict):   # skip mining.notify arrays
                    out.append(m)
    return out


class TestStratumAuth(unittest.TestCase):
    def _td(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name

    def _session(self, td, secret="s3cret"):
        node = Node(constants.REGTEST, os.path.join(td, "n"),
                    port=0, listen=False)
        self.addCleanup(node.stop)   # runs before td.cleanup (LIFO)
        conn = _FakeConn()
        return stratum.StratumSession(conn, ("127.0.0.1", 0), node,
                                      secret=secret), node

    def test_secret_file_generated(self):
        td = self._td()
        s1 = stratum._load_secret(td)
        s2 = stratum._load_secret(td)
        self.assertEqual(s1, s2)
        self.assertEqual(len(s1), 64)
        path = os.path.join(td, "stratum.secret")
        self.assertTrue(os.path.exists(path))
        if os.name != "nt":
            self.assertEqual(oct(os.stat(path).st_mode & 0o777),
                             "0o600")

    def test_env_secret_wins(self):
        td = self._td()
        os.environ["ALPHA_STRATUM_SECRET"] = "envsecret"
        try:
            self.assertEqual(stratum._load_secret(td), "envsecret")
        finally:
            del os.environ["ALPHA_STRATUM_SECRET"]

    def test_authorize_rejects_wrong_password(self):
        sess, node = self._session(self._td())
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.subscribe",
                      "params": []})
        sess._handle({"id": 2, "method": "mining.authorize",
                      "params": [addr, "wrong"]})
        res = [m for m in _results(sess) if m.get("id") == 2]
        self.assertEqual(res[0]["result"], False)
        self.assertIsNone(sess.payout_spk)

    def test_authorize_rejects_missing_password(self):
        sess, node = self._session(self._td())
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.authorize",
                      "params": [addr]})
        res = _results(sess)
        self.assertEqual(res[0]["result"], False)

    def test_authorize_accepts_secret(self):
        sess, node = self._session(self._td(), secret="hunter2")
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.authorize",
                      "params": [addr, "hunter2"]})
        res = _results(sess)
        self.assertEqual(res[0]["result"], True)
        self.assertIsNotNone(sess.payout_spk)

    def test_empty_secret_denies_all(self):
        sess, node = self._session(self._td(), secret="")
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.authorize",
                      "params": [addr, "anything"]})
        res = _results(sess)
        self.assertEqual(res[0]["result"], False)


class TestStratumPoolMode(unittest.TestCase):
    def _td(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name

    def _session(self, td, secret="pw"):
        node = Node(constants.REGTEST, os.path.join(td, "n"),
                    port=0, listen=False)
        self.addCleanup(node.stop)
        conn = _FakeConn()
        return stratum.StratumSession(conn, ("127.0.0.1", 0), node,
                                      secret=secret), node

    def _authorize_pool(self, sess, node):
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.subscribe",
                      "params": []})
        sess._handle({"id": 2, "method": "mining.authorize",
                      "params": [addr + "@pool", "pw"]})
        res = [m for m in _results(sess) if m.get("id") == 2]
        self.assertEqual(res[0]["result"], True)
        self.assertTrue(sess.pool_mode)
        self.assertEqual(sess.credit_addr, addr)
        return addr

    def test_authorize_pool_suffix(self):
        sess, node = self._session(self._td())
        self._authorize_pool(sess, node)

    def test_authorize_solo_default(self):
        sess, node = self._session(self._td())
        addr = node.wallet.new_address()
        sess._handle({"id": 1, "method": "mining.authorize",
                      "params": [addr, "pw"]})
        res = _results(sess)
        self.assertEqual(res[0]["result"], True)
        self.assertFalse(sess.pool_mode)

    def test_pool_share_credited(self):
        sess, node = self._session(self._td())
        addr = self._authorize_pool(sess, node)
        sess._build_job()
        jid = next(iter(sess.jobs))
        job = sess.jobs[jid]
        # force the share path: impossible block target, trivially easy
        # share target so any real digest counts as a share
        job["block_target"] = 0
        sess.share_target = (1 << 256) - 1
        sess._submit(["w0", jid, "00000000",
                      "%08x" % job["ts"], "00000001"])
        results = [m for m in _results(sess) if m.get("id") is None]
        self.assertTrue(any(m.get("result") is True for m in results))
        self.assertEqual(node.pool.round_shares.get(addr), 1)

    def test_stale_job_share_not_credited(self):
        sess, node = self._session(self._td())
        addr = self._authorize_pool(sess, node)
        sess._build_job()
        jid = next(iter(sess.jobs))
        job = sess.jobs[jid]
        job["block_target"] = 0
        sess.share_target = (1 << 256) - 1
        job["prev"] = b"\x11" * 32          # stale tip
        sess._submit(["w0", jid, "00000000",
                      "%08x" % job["ts"], "00000001"])
        self.assertNotIn(addr, node.pool.round_shares)

    def test_vardiff_adjusts_and_pushes(self):
        sess, node = self._session(self._td())
        self._authorize_pool(sess, node)
        sess._build_job()
        sess._vd_count = 30
        sess._vd_last -= stratum.VARDIFF_INTERVAL + 1
        old_mult = sess.share_mult
        sess._vardiff()
        # 30 shares / ~31s ≈ 0.97/s vs target 0.2/s -> target too easy,
        # mult must shrink (clamped to /4 per step)
        self.assertLess(sess.share_mult, old_mult)
        diffs = [m for m in _results(sess)
                 if m.get("method") == "mining.set_difficulty"]
        self.assertTrue(diffs)
        self.assertGreater(diffs[-1]["params"][0], 0)


if __name__ == "__main__":
    unittest.main()
