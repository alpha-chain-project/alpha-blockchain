"""Regression tests for the independent-audit fixes (AUDIT_REPORT).

Covers:
  * consensus: intra-block double-spend must be rejected BEFORE any UTXO
    mutation (previously the check was dead code and the apply phase
    raised mid-mutation, corrupting the UTXO set)
  * consensus: v0 witness programs with invalid length (not 20/32) are
    unspendable — they must not fall through to plain-script evaluation
    where `OP_0 <push>` trivially returns true
  * p2p: orphan pool is bounded and deduplicated (no-PoW memory flood)
  * p2p: oversized inv/headers/addr/locator messages are rejected
  * alphaweb: rate-limit bucket is per route-class, not per full path
"""

import os
import struct
import unittest

from alpha import constants, crypto, miner, net, script
from alpha.block import Block, BlockHeader, merkle_root, witness_commitment
from alpha.blockchain import Blockchain, ChainError
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.utils import encode_script_num, hash160, sha256d
from alpha.wallet import Wallet, WalletKey


def chain():
    return Blockchain(constants.REGTEST)


def mine(chain, key, n=1):
    for _ in range(n):
        b = miner.create_block_template(chain, None, key.script_p2wpkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)


def _spend_tx(prev_txid, vout, value, spk, key, fee=1000):
    """A signed P2WPKH spend of one UTXO back to `spk`."""
    tx = Transaction(version=2,
                     vin=[TxIn(OutPoint(prev_txid, vout))],
                     vout=[TxOut(value - fee, spk)],
                     locktime=0)
    sighash = tx.signature_hash_v0(script.script_p2pkh(key.pubkey_hash),
                                 0, value, 1)
    sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
    tx.vin[0].witness = [sig, key.pubkey]
    return tx


def _coinbase(height, subsidy, spk, tag=b"audit"):
    """Context-free-valid coinbase honoring BIP34 (height push first)."""
    return Transaction(
        version=1,
        vin=[TxIn(prevout=OutPoint(constants.COINBASE_PREV_HASH,
                                   constants.COINBASE_PREV_VOUT),
                  script_sig=(script.push_data(encode_script_num(height))
                               + b"\x00" * 2 + script.push_data(tag)),
                  sequence=0xFFFFFFFF)],
        vout=[TxOut(subsidy, spk)],
        locktime=0)


def _mineable_block(c, key, txs):
    """Assemble + PoW-solve a block on c.tip carrying `txs`."""
    height = c.height + 1
    all_txs = [_coinbase(height, c.subsidy(height), key.script_p2wpkh)] \
        + txs
    header = BlockHeader(
        version=0x20000000, prev_hash=c.tip.hash,
        merkle=merkle_root([t.txid() for t in all_txs]),
        timestamp=c.tip.header.timestamp + 1,
        bits=c.next_work_required(c.tip), nonce=0)
    block = Block(header, all_txs)
    assert miner.mine_block(block, c.params.pow_limit_bits)
    return block, height


def _mature_utxo(c, key):
    """A mature coinbase UTXO paying to key's P2WPKH script."""
    for (txid, n), coin in c.utxo.items():
        if (coin.is_coinbase
                and c.height - coin.height >= c.params.coinbase_maturity
                and coin.txout.script_pubkey == key.script_p2wpkh):
            return txid, n, coin.txout.value
    return None


class TestDoubleSpendInBlock(unittest.TestCase):
    """Two txs in one block spending the same UTXO must be rejected with
    NO UTXO-set mutation (previously 'internal: missing spend' fired
    after inputs were already popped — phantom/missing coins)."""

    def _setup(self):
        c = chain()
        key = WalletKey(crypto.generate_privkey())
        mine(c, key, 105)          # early coinbases now mature
        return c, key

    def test_double_spend_rejected_cleanly(self):
        c, key = self._setup()
        hit = _mature_utxo(c, key)
        self.assertIsNotNone(hit)
        txid, vout, value = hit

        # two DIFFERENT txs (different fee -> different txid) spending
        # the same outpoint
        tx_a = _spend_tx(txid, vout, value, key.script_p2wpkh, key, fee=1000)
        tx_b = _spend_tx(txid, vout, value, key.script_p2wpkh, key, fee=900)
        self.assertNotEqual(tx_a.txid(), tx_b.txid())

        before = dict(c.utxo)
        block, _ = _mineable_block(c, key, [tx_a, tx_b])

        with self.assertRaises(ChainError):
            c.add_block(block)

        # UTXO set untouched: spent coin still present, no phantom
        # outputs from the rejected block
        self.assertEqual(set(c.utxo), set(before))
        for k, v in before.items():
            self.assertEqual(c.utxo[k].txout.value, v.txout.value)

    def test_same_block_chain_spend_still_works(self):
        """Sanity: a tx spending an output created earlier in the SAME
        block is legal and must not trip the new check."""
        c, key = self._setup()
        hit = _mature_utxo(c, key)
        self.assertIsNotNone(hit)
        txid, vout, value = hit
        tx_a = _spend_tx(txid, vout, value, key.script_p2wpkh, key, fee=1000)
        # tx_b spends tx_a's output 0 (value-1000) created in this block
        tx_b = Transaction(version=2,
                           vin=[TxIn(OutPoint(tx_a.txid(), 0))],
                           vout=[TxOut(value - 2000, key.script_p2wpkh)],
                           locktime=0)
        sighash = tx_b.signature_hash_v0(
            script.script_p2pkh(key.pubkey_hash), 0,
            value - 1000, 1)
        sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
        tx_b.vin[0].witness = [sig, key.pubkey]

        height = c.height + 1
        # fees collected = 1000 + 1000 = 2000; coinbase built the same
        # way create_block_template does — pool share + witness
        # commitment (the spends carry witness data, so BIP141 requires it)
        reserved = os.urandom(32)
        fees = 2000
        cb = miner.create_coinbase(height, c.params, key.script_p2wpkh,
                                   fees, extra_data=b"/audit/",
                                   reserved=reserved,
                                   subsidy=c.subsidy(height))
        block = Block(txs=[cb, tx_a, tx_b])
        commitment = witness_commitment(block, reserved)
        block.txs[0] = miner.create_coinbase(
            height, c.params, key.script_p2wpkh, fees,
            extra_data=b"/audit/", reserved=reserved,
            with_commitment=commitment, subsidy=c.subsidy(height))
        block.header = BlockHeader(
            version=0x20000000, prev_hash=c.tip.hash,
            merkle=b"\x00" * 32,
            timestamp=c.tip.header.timestamp + 1,
            bits=c.next_work_required(c.tip), nonce=0)
        block.compute_merkle()
        self.assertTrue(miner.mine_block(block, c.params.pow_limit_bits))
        c.add_block(block)   # must NOT raise
        self.assertEqual(c.height, height)


class TestWitnessProgramV0Length(unittest.TestCase):
    """v0 witness program with size != 20/32 must be unspendable, not
    anyone-can-spend via plain-script evaluation."""

    def _spend_ctx(self):
        return Transaction(version=2,
                           vin=[TxIn(OutPoint(b"\x03" * 32, 0))],
                           vout=[TxOut(1, script.script_p2pkh(b"\x00" * 20))],
                           locktime=0)

    def test_bad_v0_program_rejected(self):
        # OP_0 <push 33 bytes>: v0 witness program, invalid length.
        # Pre-fix this executed as a plain script and evaluated TRUE.
        bad_spk = bytes([script.OP_0, 33]) + b"\x11" * 33
        with self.assertRaises(script.ScriptError):
            script.verify_script(b"", bad_spk, self._spend_ctx(), 0,
                                 10_000, script.STANDARD_SCRIPT_FLAGS)

    def test_bad_v0_program_rejected_via_p2sh(self):
        # same malformed program wrapped in P2SH must also fail
        redeem = bytes([script.OP_0, 33]) + b"\x11" * 33
        p2sh = script.script_p2sh(hash160(redeem))
        spend = self._spend_ctx()
        spend.vin[0].script_sig = script.push_data(redeem)
        with self.assertRaises(script.ScriptError):
            script.verify_script(spend.vin[0].script_sig, p2sh, spend, 0,
                                 10_000, script.STANDARD_SCRIPT_FLAGS)

    def test_unknown_witness_version_still_anyone_can_spend(self):
        # v2+ programs remain anyone-can-spend per BIP141
        spk = bytes([script.OP_2]) + bytes([20]) + b"\x22" * 20
        self.assertTrue(script.verify_script(
            b"", spk, self._spend_ctx(), 0, 10_000,
            script.STANDARD_SCRIPT_FLAGS))


class TestOrphanPoolBounds(unittest.TestCase):
    def _fake_orphan(self, tag, prev):
        cb = Transaction(
            version=1,
            vin=[TxIn(prevout=OutPoint(
                constants.COINBASE_PREV_HASH,
                constants.COINBASE_PREV_VOUT),
                script_sig=script.push_data(b"\x01") + b"\x00" * 4
                + script.push_data(tag),
                sequence=0xFFFFFFFF)],
            vout=[TxOut(1, b"\x51\x51")],   # OP_TRUE OP_TRUE
            locktime=0)
        h = BlockHeader(version=1, prev_hash=prev,
                        merkle=cb.txid(), timestamp=1,
                        bits=constants.POW_LIMIT_BITS, nonce=0)
        return Block(h, [cb])

    def test_orphan_dedup_and_cap(self):
        c = chain()
        b1 = self._fake_orphan(b"a", b"\x09" * 32)
        for _ in range(3):
            with self.assertRaises(ChainError):
                c.add_block(b1)
        self.assertEqual(c._orphan_count(), 1)

        # flood beyond MAX_ORPHANS — pool must stay bounded
        for i in range(c.MAX_ORPHANS + 20):
            blk = self._fake_orphan(b"flood%04d" % i,
                                    bytes([i % 256]) * 32)
            try:
                c.add_block(blk)
            except ChainError:
                pass
        self.assertLessEqual(c._orphan_count(), c.MAX_ORPHANS)
        self.assertLessEqual(c._orphan_bytes, c.MAX_ORPHAN_BYTES)


class TestWireMessageCaps(unittest.TestCase):
    def test_inv_cap(self):
        payload = net.ser_compact_size(net.MAX_INV_ITEMS + 1) + b"\x00" * 40
        with self.assertRaises(net.NetError):
            net.unpack_inv(payload)

    def test_headers_cap(self):
        payload = net.ser_compact_size(net.MAX_HEADERS_ITEMS + 1)
        with self.assertRaises(net.NetError):
            net.unpack_headers(payload)

    def test_addr_cap(self):
        payload = net.ser_compact_size(net.MAX_ADDR_ITEMS + 1)
        with self.assertRaises(net.NetError):
            net.unpack_addr(payload)

    def test_locator_cap(self):
        payload = struct.pack("<i", 70015) + net.ser_compact_size(
            net.MAX_GETHEADERS_LOCATOR + 1)
        with self.assertRaises(net.NetError):
            net.unpack_getheaders(payload)


class TestAlphawebRateLimitBucket(unittest.TestCase):
    """The limiter key must be the route class — distinct path params
    must share one bucket (previously each address got its own limit)."""

    def test_bucket_is_route_class(self):
        import alphaweb
        rl = alphaweb.RateLimiter()
        for _ in range(20):
            self.assertTrue(rl.allow("address:1.2.3.4", 20, 60))
        # 21st request in window must be denied — same bucket regardless
        # of which address path produced it
        self.assertFalse(rl.allow("address:1.2.3.4", 20, 60))
        # a DIFFERENT route class still allowed
        self.assertTrue(rl.allow("tx:1.2.3.4", 120, 60))


class TestTapscriptSuccess(unittest.TestCase):
    """BIP342: a tapscript that finishes false must not spend.

    `<pk> OP_CHECKSIG` with an empty signature used to succeed, because
    NULLFAIL allows an empty sig and the script-path evaluator never
    looked at the stack.
    """

    def _taproot(self, tapscript: bytes):
        from alpha import schnorr
        priv = crypto.generate_privkey()
        leaf = schnorr.tapleaf_hash(tapscript)
        internal = schnorr.xonly_pubkey(priv)
        P = schnorr._lift_x(int.from_bytes(internal, "big"))
        tweak = int.from_bytes(
            schnorr._tagged("TapTweak", internal + leaf), "big") % crypto.ORDER_N
        Q = crypto.point_add(P, crypto.point_mul(tweak))
        parity = Q[1] & 1
        cb = schnorr.control_block(internal, leaf, [], parity=parity)
        program = schnorr.taproot_pubkey(priv, leaf)
        spk = bytes([script.OP_1, 32]) + program
        return spk, cb, priv

    def _tx(self, spk, witness):
        tx = Transaction(version=2,
                         vin=[TxIn(OutPoint(b"\x11" * 32, 0))],
                         vout=[TxOut(1, spk)], locktime=0)
        tx.vin[0].witness = witness
        return tx

    def test_empty_checksig_rejected(self):
        from alpha import schnorr
        xonly = schnorr.xonly_pubkey(crypto.generate_privkey())
        tapscript = script.push_data(xonly) + bytes([script.OP_CHECKSIG])
        spk, cb, _priv = self._taproot(tapscript)
        tx = self._tx(spk, [b"", tapscript, cb])
        prevouts = {"amounts": [1000], "spks": [spk]}
        with self.assertRaises(script.ScriptError):
            script.verify_script(b"", spk, tx, 0, 1000,
                                 script.STANDARD_SCRIPT_FLAGS,
                                 all_prevouts=prevouts)

    def test_op_true_script_path_ok(self):
        tapscript = bytes([script.OP_1])
        spk, cb, _priv = self._taproot(tapscript)
        tx = self._tx(spk, [tapscript, cb])
        prevouts = {"amounts": [1000], "spks": [spk]}
        self.assertTrue(script.verify_script(
            b"", spk, tx, 0, 1000, script.STANDARD_SCRIPT_FLAGS,
            all_prevouts=prevouts))

    def test_op_false_script_path_rejected(self):
        tapscript = bytes([script.OP_0])
        spk, cb, _priv = self._taproot(tapscript)
        tx = self._tx(spk, [tapscript, cb])
        prevouts = {"amounts": [1000], "spks": [spk]}
        with self.assertRaises(script.ScriptError):
            script.verify_script(b"", spk, tx, 0, 1000,
                                 script.STANDARD_SCRIPT_FLAGS,
                                 all_prevouts=prevouts)


class TestSighashSingleCommitsSequence(unittest.TestCase):
    def test_sequence_changes_single_sighash(self):
        from alpha.transaction import SIGHASH_SINGLE
        prev = OutPoint(b"\x01" * 32, 0)
        tx = Transaction(version=2,
                         vin=[TxIn(prev, sequence=1)],
                         vout=[TxOut(50, b"\x51")], locktime=0)
        h1 = tx.signature_hash_v1(0, [100], [b"\x51"], SIGHASH_SINGLE)
        tx.vin[0].sequence = 2
        h2 = tx.signature_hash_v1(0, [100], [b"\x51"], SIGHASH_SINGLE)
        self.assertNotEqual(h1, h2)


class TestMerkleMutation(unittest.TestCase):
    def test_duplicated_tail_rejected(self):
        tx = Transaction(version=1,
                         vin=[TxIn(OutPoint(b"\x02" * 32, 0),
                                   script_sig=b"\x01")],
                         vout=[TxOut(1, b"\x51")], locktime=0)
        block = Block(txs=[tx, tx])
        block.compute_merkle()
        self.assertFalse(block.check_merkle())

    def test_odd_count_not_mutated(self):
        flag = [False]
        merkle_root([b"\x11" * 32, b"\x22" * 32, b"\x33" * 32], flag)
        self.assertFalse(flag[0])


class TestBip68Distance(unittest.TestCase):
    def test_sequence_one_spendable_next_block(self):
        from alpha.blockchain import UTXO
        prev = OutPoint(b"\xab" * 32, 0)
        tx = Transaction(version=2, vin=[TxIn(prev, sequence=1)],
                         vout=[TxOut(1, b"\x51")], locktime=0)
        coin = UTXO(TxOut(2, b"\x51"), 100, False, 0)
        coins = {prev.key(): coin}
        self.assertFalse(
            Blockchain._sequence_locks_ok(tx, coins, 100, 0))
        self.assertTrue(
            Blockchain._sequence_locks_ok(tx, coins, 101, 0))


class TestSupplyCapAtomic(unittest.TestCase):
    def test_over_cap_leaves_utxo_untouched(self):
        c = chain()
        key = WalletKey(crypto.generate_privkey())
        before = set(c.utxo)
        issued = constants.MAX_MONEY - 1
        c._issued = issued
        block = miner.create_block_template(c, None, key.script_p2wpkh)
        self.assertTrue(miner.mine_block(block, c.params.pow_limit_bits))
        with self.assertRaises(ChainError):
            c.add_block(block)
        self.assertEqual(set(c.utxo), before)
        self.assertEqual(c._issued, issued)
        self.assertEqual(c.height, 0)


class TestRbfDescendantFees(unittest.TestCase):
    def test_descendant_fee_is_part_of_hurdle(self):
        from alpha.mempool import Mempool, MempoolEntry
        mp = Mempool(chain())
        parent = Transaction(
            version=2,
            vin=[TxIn(OutPoint(b"\x04" * 32, 0), sequence=0xFFFFFFFD)],
            vout=[TxOut(1, b"\x51")], locktime=0)
        child = Transaction(
            version=2,
            vin=[TxIn(OutPoint(parent.txid(), 0), sequence=0xFFFFFFFD)],
            vout=[TxOut(1, b"\x51")], locktime=0)
        mp.txs[parent.txid()] = MempoolEntry(parent, 10, 0)
        mp.txs[child.txid()] = MempoolEntry(child, 5000, 0)
        self.assertEqual(mp._check_rbf(child, {parent.txid()}), 5010)


if __name__ == "__main__":
    unittest.main()
