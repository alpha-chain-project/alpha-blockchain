"""Addrman: prefix-bucketed, Sybil/eclipses-resistant address table."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha.addrman import AddrManager, group_key, is_public_ip
from alpha import constants
from alpha.node import Node


def _ips(prefix: str, n: int, start: int = 1):
    a, b = prefix.split(".")
    return [f"{a}.{b}.{i // 250 + 1}.{(i % 250) + start}" for i in range(n)]


class TestAddrMan(unittest.TestCase):
    def test_group_key_prefixes(self):
        self.assertEqual(group_key("1.2.3.4"), group_key("1.2.9.9"))
        self.assertNotEqual(group_key("1.2.3.4"), group_key("1.3.3.4"))
        self.assertEqual(group_key("2001:db8::1"), group_key("2001:db8::ffff"))
        self.assertNotEqual(group_key("2001:db8::1"), group_key("2001:db9::1"))

    def test_is_public_ip(self):
        self.assertTrue(is_public_ip("8.8.8.8"))
        self.assertFalse(is_public_ip("192.168.1.1"))
        self.assertFalse(is_public_ip("10.0.0.1"))
        self.assertFalse(is_public_ip("127.0.0.1"))
        self.assertFalse(is_public_ip("169.254.1.1"))
        self.assertFalse(is_public_ip("224.0.0.1"))
        self.assertFalse(is_public_ip("0.0.0.0"))
        self.assertFalse(is_public_ip("not-an-ip"))
        self.assertTrue(is_public_ip("2001:4860:4860::8888"))
        self.assertFalse(is_public_ip("::1"))
        self.assertFalse(is_public_ip("fd00::1"))

    def test_per_group_cap(self):
        am = AddrManager()
        # flood one /16 with 100 addrs — cap must hold
        for i, ip in enumerate(_ips("9.9", 100)):
            am.add(ip, 8333 + (i % 100))
        total_in_group = sum(len(b) for k, b in am._groups.items()
                             if k == "4:9.9")
        self.assertLessEqual(total_in_group, AddrManager.MAX_PER_GROUP)

    def test_total_cap(self):
        am = AddrManager()
        i = 0
        for a in range(1, 60):
            for b in range(1, 60):
                am.add(f"{a}.{b}.1.1", 8333)
                i += 1
        self.assertLessEqual(len(am), AddrManager.MAX_ADDRS)

    def test_select_diversity(self):
        """One flooded prefix cannot dominate dial selection."""
        am = AddrManager()
        for i in range(60):
            am.add(f"6.6.{i // 200 + 1}.{i % 200 + 1}", 8333)   # one /16
        for j in range(10):
            am.add(f"{10 + j}.1.1.1", 8333)                    # 10 prefixes
        picks = am.select(20)
        prefixes = {group_key(ip) for ip, _ in picks}
        # all 10 honest prefixes must appear despite the flood
        for j in range(10):
            self.assertIn(f"4:{10 + j}.1", prefixes)

    def test_select_excludes_connected(self):
        am = AddrManager()
        am.add("8.8.8.8", 8333)
        am.add("1.1.1.1", 8333)
        picks = am.select(5, {"8.8.8.8"})
        self.assertNotIn(("8.8.8.8", 8333), picks)

    def test_feeler_eviction(self):
        am = AddrManager()
        am.add("8.8.4.4", 8333)
        # first failure tolerated, second hits FEELER_FAIL_LIMIT -> evicted
        self.assertTrue(am.note_feeler("8.8.4.4", 8333, False))
        self.assertFalse(am.note_feeler("8.8.4.4", 8333, False))
        self.assertFalse(("8.8.4.4", 8333) in am)
        self.assertEqual(len(am), 0)
        # success resets the counter
        am.add("8.8.4.5", 8333)
        am.note_feeler("8.8.4.5", 8333, False)
        am.note_feeler("8.8.4.5", 8333, True)
        am.note_feeler("8.8.4.5", 8333, False)
        self.assertTrue(("8.8.4.5", 8333) in am)

    def test_dedupe_refresh(self):
        am = AddrManager()
        self.assertTrue(am.add("8.8.8.8", 8333))
        self.assertFalse(am.add("8.8.8.8", 8333))   # refresh, not new
        self.assertEqual(len(am), 1)

    def test_invalid_port_rejected(self):
        am = AddrManager()
        self.assertFalse(am.add("8.8.8.8", 0))
        self.assertFalse(am.add("8.8.8.8", 70000))
        self.assertEqual(len(am), 0)


class TestLearnAddr(unittest.TestCase):
    """Gossip addrs pool silently; no immediate dial, private IPs drop."""

    def _node(self, td):
        return Node(constants.REGTEST, os.path.join(td, "n"),
                    port=0, listen=False)

    def test_private_ip_dropped_on_public_net(self):
        # emulate mainnet params for the filter path
        import alpha.constants as C
        from dataclasses import replace
        main = replace(C.REGTEST, name="mainnet")
        with tempfile.TemporaryDirectory() as td:
            node = Node(main, os.path.join(td, "n"), port=0, listen=False)
            node._learn_addr("192.168.1.5", 8333)
            node._learn_addr("8.8.8.8", 8333)
            self.assertNotIn(("192.168.1.5", 8333), node.addr_pool)
            self.assertIn(("8.8.8.8", 8333), node.addr_pool)
            node.stop()

    def test_regtest_allows_private(self):
        with tempfile.TemporaryDirectory() as td:
            node = self._node(td)
            node._learn_addr("192.168.1.5", 8333)
            self.assertIn(("192.168.1.5", 8333), node.addr_pool)
            node.stop()

    def test_msg_addr_does_not_dial(self):
        """_msg_addr must only pool — never trigger connect_peer."""
        import alpha.node as node_mod
        calls = []
        orig = node_mod.net.connect_peer
        node_mod.net.connect_peer = lambda *a, **k: calls.append(a) or None
        try:
            with tempfile.TemporaryDirectory() as td:
                node = self._node(td)
                payload = __import__("alpha.net", fromlist=["pack_addr"]) \
                    .pack_addr([(1, "8.8.8.8", 8333, 0)])

                class FakePeer:
                    addr = ("1.2.3.4", 9999)
                node._msg_addr(FakePeer(), payload)
                self.assertEqual(calls, [])
                self.assertIn(("8.8.8.8", 8333), node.addr_pool)
                node.stop()
        finally:
            node_mod.net.connect_peer = orig


class TestSeedDial(unittest.TestCase):
    """The other seed is dialed even when some other peer is up, and a
    dead half-open socket does not count as a connection."""

    def test_targets_skip_self_and_live_peer(self):
        with tempfile.TemporaryDirectory() as td:
            node = Node(constants.REGTEST, os.path.join(td, "n"),
                        port=0, listen=False)
            node._resolved_seeds = lambda: [
                ("self.example", "10.0.0.1", 8333),
                ("seed2.example", "10.0.0.2", 8333),
            ]
            node._own_ips = lambda: {"10.0.0.1"}

            class P:
                def __init__(self, ip, hs, age):
                    self.alive = True
                    self.addr = (ip, 8333)
                    self.handshake_done = hs
                    self.connected_at = __import__("time").time() - age

            node.peers.append(P("10.0.0.2", True, 500))
            self.assertEqual(node.seed_dial_targets(), [])
            node.peers.clear()
            node.peers.append(P("10.0.0.2", False, 5))
            self.assertEqual(node.seed_dial_targets(), [])
            node.peers.clear()
            node.peers.append(P("10.0.0.2", False, 30))
            self.assertEqual(
                node.seed_dial_targets(),
                [("seed2.example", "10.0.0.2", 8333)])
            node.peers.clear()
            inbound = P("10.0.0.2", True, 500)
            inbound.addr = ("10.0.0.2", 59296)
            inbound.inbound = True
            node.peers.append(inbound)
            self.assertEqual(node.seed_dial_targets(), [])
            node.peers.clear()
            node.stop()

    def test_silent_peer_is_dropped_so_seed_can_redial(self):
        with tempfile.TemporaryDirectory() as td:
            node = Node(constants.REGTEST, os.path.join(td, "n"),
                        port=0, listen=False)
            node._resolved_seeds = lambda: [
                ("seed2.example", "10.0.0.2", 8333),
            ]
            node._own_ips = lambda: set()

            class P:
                def __init__(self):
                    self.alive = True
                    self.addr = ("10.0.0.2", 8333)
                    self.handshake_done = True
                    self.connected_at = 1000
                    self.last_recv = 1000
                    self.last_pong = 1000

                def close(self):
                    self.alive = False

            peer = P()
            node.peers.append(peer)
            self.assertEqual(node.seed_dial_targets(now=1010), [])
            self.assertEqual(node.drop_silent_peers(now=1010), 0)
            self.assertEqual(node.drop_silent_peers(now=1100), 1)
            self.assertFalse(peer.alive)
            node.peers.clear()
            self.assertEqual(
                node.seed_dial_targets(now=1100),
                [("seed2.example", "10.0.0.2", 8333)])
            node.stop()


if __name__ == "__main__":
    unittest.main()
