"""Post-quantum signatures: ML-DSA primitives, hybrid mode, and
witness-v2 script spends (script_p2pq)."""
import os
import unittest

from alpha import constants, crypto, pqc
from alpha import script as sc
from alpha.transaction import (OutPoint, SIGHASH_ALL, Transaction, TxIn,
                               TxOut)

FLAGS = sc.STANDARD_SCRIPT_FLAGS


def _spend_tx(spk, witness):
    tx = Transaction(
        vin=[TxIn(OutPoint(b"\x11" * 32, 0))],
        vout=[TxOut(90_000, spk)])
    tx.vin[0].witness = witness
    return tx


class TestPQPrimitives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pqc.pq_available():
            raise unittest.SkipTest("pqcrypto not installed")

    def test_keygen_sign_verify(self):
        pk, sk = pqc.pq_keygen()
        self.assertEqual(len(pk), pqc.ML_DSA_65_PK_LEN)
        self.assertEqual(len(sk), pqc.ML_DSA_65_SK_LEN)
        msg = os.urandom(64)
        sig = pqc.pq_sign(sk, msg)
        self.assertEqual(len(sig), pqc.ML_DSA_65_SIG_LEN)
        self.assertTrue(pqc.pq_verify(pk, msg, sig))
        self.assertFalse(pqc.pq_verify(pk, os.urandom(64), sig))

    def test_hybrid_roundtrip(self):
        priv = 0xC0FFEE
        pub = crypto.serialize_pubkey(
            crypto.pubkey_from_privkey(priv), True)
        pqpk, pqsk = pqc.pq_keygen()
        msg = os.urandom(32)
        sig = pqc.hybrid_sign(priv, pqsk, msg)
        self.assertEqual(len(sig), pqc.HYBRID_SIG_LEN)
        self.assertTrue(pqc.hybrid_verify(pub, pqpk, msg, sig))
        # wrong PQ key must fail even with valid ECDSA half
        pqpk2, _ = pqc.pq_keygen()
        self.assertFalse(pqc.hybrid_verify(pub, pqpk2, msg, sig))
        # wrong secp key must fail even with valid PQ half
        pub2 = crypto.serialize_pubkey(
            crypto.pubkey_from_privkey(999), True)
        self.assertFalse(pqc.hybrid_verify(pub2, pqpk, msg, sig))


class TestPQScriptSpend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pqc.pq_available():
            raise unittest.SkipTest("pqcrypto not installed")
        cls.priv = 0xBEEF
        cls.pub = crypto.serialize_pubkey(
            crypto.pubkey_from_privkey(cls.priv), True)
        cls.pqpk, cls.pqsk = pqc.pq_keygen()

    def _verify(self, spk, tx):
        prevouts = {"amounts": [100_000], "spks": [spk]}
        return sc.verify_script(b"", spk, tx, 0, 100_000, FLAGS,
                                all_prevouts=prevouts)

    def test_hybrid_spend(self):
        spk = sc.script_p2pq(self.pqpk, secp_pubkey=self.pub)
        tx = _spend_tx(spk, [])
        sigh = tx.signature_hash_v1(0, [100_000], [spk], SIGHASH_ALL)
        tx.vin[0].witness = [
            pqc.hybrid_sign(self.priv, self.pqsk, sigh),
            self.pub + self.pqpk]
        self._verify(spk, tx)

    def test_hybrid_spend_tampered(self):
        spk = sc.script_p2pq(self.pqpk, secp_pubkey=self.pub)
        tx = _spend_tx(spk, [])
        sigh = tx.signature_hash_v1(0, [100_000], [spk], SIGHASH_ALL)
        sig = bytearray(pqc.hybrid_sign(self.priv, self.pqsk, sigh))
        sig[100] ^= 1
        tx.vin[0].witness = [bytes(sig), self.pub + self.pqpk]
        with self.assertRaises(sc.ScriptError):
            self._verify(spk, tx)

    def test_pq_only_spend(self):
        spk = sc.script_p2pq(self.pqpk)
        tx = _spend_tx(spk, [])
        sigh = tx.signature_hash_v1(0, [100_000], [spk], SIGHASH_ALL)
        tx.vin[0].witness = [pqc.pq_sign(self.pqsk, sigh), self.pqpk]
        self._verify(spk, tx)

    def test_wrong_keys_commitment_fails(self):
        spk = sc.script_p2pq(self.pqpk, secp_pubkey=self.pub)
        other_pk, _ = pqc.pq_keygen()
        tx = _spend_tx(spk, [])
        sigh = tx.signature_hash_v1(0, [100_000], [spk], SIGHASH_ALL)
        tx.vin[0].witness = [
            pqc.hybrid_sign(self.priv, self.pqsk, sigh),
            self.pub + other_pk]          # commitment won't match
        with self.assertRaises(sc.ScriptError):
            self._verify(spk, tx)

    def test_pq_sigops_cost(self):
        spk = sc.script_p2pq(self.pqpk)
        self.assertEqual(
            sc.count_witness_sigops(spk, b"", [b"\x00" * 3309, self.pqpk]),
            sc.PQ_SIGOPS_COST)


class TestPQWallet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pqc.pq_available():
            raise unittest.SkipTest("pqcrypto not installed")

    def test_pq_address_and_spend(self):
        import tempfile, os
        from alpha import constants
        from alpha.wallet import Wallet
        p = os.path.join(tempfile.mkdtemp(), "w.json")
        w = Wallet(constants.REGTEST, p)
        addr, spk = w.new_pq_address()
        self.assertTrue(addr.startswith("alpha"))
        tx = _spend_tx(spk, [])
        prevouts = {"amounts": [100_000], "spks": [spk]}
        tx.vin[0].witness = w.sign_pq_input(0, tx, 0, prevouts)
        sc.verify_script(b"", spk, tx, 0, 100_000, FLAGS,
                         all_prevouts=prevouts)

    def test_pq_keys_survive_encryption(self):
        import tempfile, os, json
        from alpha import constants
        from alpha.wallet import Wallet
        p = os.path.join(tempfile.mkdtemp(), "w.json")
        w = Wallet(constants.REGTEST, p)
        w.new_pq_address()
        w.encrypt("pw")
        data = json.load(open(p))
        self.assertEqual(len(data.get("pqkeys", [])), 1)
        w2 = Wallet(constants.REGTEST, p)
        w2.unlock("pw", 60)
        self.assertEqual(len(w2.pq_addresses()), 1)


class TestPoWv2(unittest.TestCase):
    """PoW-v2: version-gated sha256d+sha3-256 work hash + activation."""

    def _header(self, version, nonce=0):
        from alpha.block import BlockHeader
        return BlockHeader(version=version, prev_hash=b"\x01" * 32,
                           merkle=b"\x02" * 32, timestamp=1_700_000_000,
                           bits=0x207FFFFF, nonce=nonce)

    def test_pow_digest_differs_by_version(self):
        from alpha.block import pow_digest
        from alpha.utils import sha256d
        ser = self._header(1).serialize()
        self.assertEqual(pow_digest(ser, 1), sha256d(ser))
        v2 = pow_digest(ser, constants.POW_V2_MIN_VERSION)
        self.assertNotEqual(v2, sha256d(ser))
        self.assertEqual(len(v2), 32)

    def test_mine_block_v2_finds_work(self):
        """End-to-end: a v2 block must be mineable and self-consistent."""
        from alpha.blockchain import Blockchain
        from alpha import miner
        from alpha.wallet import WalletKey
        chain = Blockchain(constants.REGTEST)
        for _ in range(3):
            b = miner.create_block_template(
                chain, None, WalletKey(7).script_p2pkh)
            self.assertGreaterEqual(
                b.header.version, constants.POW_V2_MIN_VERSION)
            self.assertTrue(miner.mine_block(
                b, chain.params.pow_limit_bits))
            self.assertTrue(b.header.check_pow(
                chain.params.pow_limit_bits))
            chain.add_block(b)

    def test_pow_v2_height_enforcement(self):
        """Past pow_v2_height, v1-version blocks are rejected."""
        from alpha.blockchain import Blockchain, ChainError
        from alpha import miner
        params = constants.REGTEST
        chain = Blockchain(params)
        # simulate: craft params-like object with pow_v2_height=2
        from dataclasses import replace
        from alpha.wallet import WalletKey
        p2 = replace(params, pow_v2_height=2)
        chain2 = Blockchain(p2)
        # height 1 is below activation — a normal v2 block must pass
        b0 = miner.create_block_template(
            chain2, None, WalletKey(8).script_p2pkh)
        assert miner.mine_block(b0, chain2.params.pow_limit_bits)
        chain2.add_block(b0)
        # height 2 >= pow_v2_height — a v1-version block must be rejected
        b = miner.create_block_template(
            chain2, None, WalletKey(8).script_p2pkh)
        b.header.version = 1
        b._hash = None
        try:
            chain2.add_block(b)
            self.fail("v1 block accepted past pow_v2_height")
        except ChainError as e:
            self.assertIn("PoW v2", str(e))


if __name__ == "__main__":
    unittest.main()
