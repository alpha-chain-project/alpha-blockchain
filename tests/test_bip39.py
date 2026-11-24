"""BIP39 mnemonic: official vectors + wallet integration."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import bip39, bip32, constants
from alpha.wallet import Wallet


class TestBIP39(unittest.TestCase):
    # official BIP39 entropy->mnemonic vectors
    VECTORS = [
        (bytes(16),
         "abandon abandon abandon abandon abandon abandon "
         "abandon abandon abandon abandon abandon about"),
        (bytes([0x7F] * 16),
         "legal winner thank year wave sausage worth useful "
         "legal winner thank yellow"),
        (bytes([0x80] * 16),
         "letter advice cage absurd amount doctor acoustic avoid "
         "letter advice cage above"),
        (bytes.fromhex("9e885d952ad362caeb4efe34a8e91bd2"),
         "ozone drill grab fiber curtain grace pudding thank "
         "cruise elder eight picnic"),
        (bytes.fromhex(
            "f585c11aec520db57dd353c69554b21a89b20fb0650966fa0a9d"
            "6f74fd989d8f"),
         "void come effort suffer camp survey warrior heavy shoot "
         "primary clutch crush open amazing screen patrol group space "
         "point ten exist slush involve unfold"),
    ]

    def test_entropy_to_mnemonic_vectors(self):
        for entropy, words in self.VECTORS:
            self.assertEqual(bip39.entropy_to_mnemonic(entropy), words)

    def test_mnemonic_to_entropy_roundtrip(self):
        for entropy, words in self.VECTORS:
            self.assertEqual(bip39.mnemonic_to_entropy(words), entropy)

    def test_seed_vector(self):
        # official BIP39 seed vector (mnemonic + passphrase "TREZOR")
        m = "abandon " * 11 + "about"
        seed = bip32.seed_from_mnemonic(m, "TREZOR")
        self.assertEqual(
            seed.hex(),
            "c55257c360c07c72029aebc1b53c05ed0362ada38ead3e3e9efa3"
            "708e53495531f09a6987599d18264c1e1c92f2cf141630c7a3c"
            "4ab7c81b2f001698e7463b04")

    def test_generate_and_validate(self):
        words, entropy = bip39.generate(16)
        self.assertEqual(len(words.split()), 12)
        self.assertEqual(len(entropy), 16)
        self.assertTrue(bip39.validate(words))
        self.assertTrue(bip39.validate(words.upper()))  # case-insensitive
        # corrupted word -> checksum fail
        bad = words.split()
        bad[0] = "zebra" if bad[0] != "zebra" else "apple"
        self.assertFalse(bip39.validate(" ".join(bad)))
        # wrong word count
        self.assertFalse(bip39.validate("abandon abandon abandon"))
        # unknown word
        self.assertFalse(bip39.validate("abandon " * 11 + "notaword"))

    def test_hd_from_mnemonic_matches_seed(self):
        words, _ = bip39.generate(16)
        with tempfile.TemporaryDirectory() as td:
            w = Wallet(constants.REGTEST, os.path.join(td, "w.json"))
            k1 = w.init_hd_mnemonic(words)
            w2 = Wallet(constants.REGTEST, None)
            k2 = w2.init_hd_mnemonic(words)
            # same mnemonic -> same master pubkey
            self.assertEqual(k1.pub, k2.pub)
            # derived addresses match
            a1 = w.new_address("bech32")
            w3 = Wallet(constants.REGTEST, None)
            w3.init_hd_mnemonic(words)
            a3 = w3.new_address("bech32")
            self.assertEqual(a1, a3)

    def test_mnemonic_persisted_and_restored(self):
        words, _ = bip39.generate(16)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "w.json")
            w = Wallet(constants.REGTEST, path)
            w.init_hd_mnemonic(words)
            addr = w.new_address("bech32")
            w.save()
            w2 = Wallet(constants.REGTEST, path)
            self.assertEqual(w2.mnemonic(), " ".join(words.split()))
            # derived keys are restored from disk
            w3 = Wallet(constants.REGTEST, path)
            self.assertEqual(len(w3.keys), 1)
            self.assertEqual(w3.hd_index, 1)

    def test_importmnemonic_rejects_bad_checksum(self):
        from alpha.rpc import RPCMethods, RPCError
        with tempfile.TemporaryDirectory() as td:
            node = type("N", (), {})()
            node.wallet = Wallet(constants.REGTEST, None)
            m = RPCMethods(node)
            with self.assertRaises(RPCError):
                m.importmnemonic("abandon " * 11 + "aboutx")
            m.importmnemonic("abandon " * 11 + "about")
            self.assertIsNotNone(node.wallet.mnemonic())


if __name__ == "__main__":
    unittest.main()
