"""Wallet: key management (WIF), addresses, coin selection, and signing.

Supports the same key/address machinery as Bitcoin:
  * WIF private keys (Base58Check, compressed/uncompressed)
  * P2PKH legacy addresses, P2SH-wrapped P2WPKH, native bech32 P2WPKH
  * largest-first coin selection with change handling
  * ECDSA signing (legacy sighash + BIP143 for segwit inputs)
"""

import base64
import hashlib
import json
import os
from dataclasses import dataclass

from . import constants, crypto, script
from .base58 import b58decode_check, b58encode_check
from .bech32 import encode_segwit_address
from .transaction import (
    SIGHASH_ALL, OutPoint, Transaction, TxIn, TxOut,
)
from .utils import hash160, ser_varstr, sha256d

ADDRTYPE_LEGACY = "legacy"              # P2PKH  ("1...")
ADDRTYPE_P2SH_SEGWIT = "p2sh-segwit"    # P2SH-P2WPKH ("3...")
ADDRTYPE_BECH32 = "bech32"              # P2WPKH ("alpha1...")
ADDRTYPE_TAPROOT = "taproot"            # P2TR   ("alpha1p...")

# Signed-message prefix (Bitcoin uses "Bitcoin Signed Message:\n")
MESSAGE_PREFIX = b"Alpha Signed Message:\n"


def _iv_for(pubkey: bytes) -> bytes:
    """Per-key AES IV, like Bitcoin's use of the pubkey hash."""
    return hash160(pubkey)[:16]


def _seal(secret: bytes) -> bytes:
    """Append a SHA-256 tag so AES-CBC decryption can detect a wrong key.

    CBC has no authentication. Without this tag an encrypted wallet that
    holds no secp256k1 key (empty, or PQ-only) accepts every passphrase
    and then encrypts new keys under garbage.
    """
    return secret + hashlib.sha256(secret).digest()


def _open_master(blob: bytes) -> bytes:
    """Recover a 32-byte master key. New wallets carry a checksum;
    32-byte blobs are the pre-checksum format and are returned as-is
    (callers still check them against a pubkey)."""
    if (len(blob) == 64
            and hashlib.sha256(blob[:32]).digest() == blob[32:]):
        return blob[:32]
    if len(blob) == 32:
        return blob
    raise ValueError("bad passphrase")


def _p2tr_program_from_pubkey(pub: bytes) -> bytes:
    """P2TR output program (x-only tweaked key) from any pubkey bytes."""
    from . import crypto as _c
    from .transaction import hashlib_tagged
    p = _c.parse_pubkey(pub)
    if p[1] & 1:
        p = _c.point_neg(p)
    t = int.from_bytes(hashlib_tagged("TapTweak", p[0].to_bytes(32, "big")),
                       "big") % _c.ORDER_N
    q = _c.point_add(p, _c.point_mul(t))
    return q[0].to_bytes(32, "big")


def _p2tr_script_from_pubkey(pub: bytes) -> bytes:
    return b"\x51\x20" + _p2tr_program_from_pubkey(pub)


def _scripts_for_pubkey(pub: bytes):
    """All standard scriptPubKeys for a pubkey (all spend types)."""
    h = hash160(pub)
    return (script.script_p2pkh(h), script.script_p2wpkh(h),
            script.script_p2sh(hash160(script.script_p2wpkh(h))),
            _p2tr_script_from_pubkey(pub))


# ---------------------------------------------------------------------------
# WIF
# ---------------------------------------------------------------------------
def wif_encode(priv: int, params, compressed: bool = True) -> str:
    payload = bytes([params.base58_secret_key]) + priv.to_bytes(32, "big")
    if compressed:
        payload += b"\x01"
    return b58encode_check(payload)


def wif_decode(wif: str, params):
    payload = b58decode_check(wif)
    if payload[0] != params.base58_secret_key:
        raise ValueError("wrong WIF network prefix")
    if len(payload) == 34 and payload[-1] == 0x01:
        return int.from_bytes(payload[1:33], "big"), True
    if len(payload) == 33:
        return int.from_bytes(payload[1:33], "big"), False
    raise ValueError("bad WIF payload")


# ---------------------------------------------------------------------------
# Wallet
# ---------------------------------------------------------------------------
@dataclass
class WalletKey:
    priv: int
    compressed: bool = True

    @property
    def pubkey_point(self):
        return crypto.pubkey_from_privkey(self.priv)

    @property
    def pubkey(self) -> bytes:
        return crypto.serialize_pubkey(self.pubkey_point, self.compressed)

    @property
    def pubkey_hash(self) -> bytes:
        return hash160(self.pubkey)

    @property
    def redeem_p2wpkh(self) -> bytes:
        return script.script_p2wpkh(self.pubkey_hash)

    @property
    def script_p2pkh(self) -> bytes:
        return script.script_p2pkh(self.pubkey_hash)

    @property
    def script_p2wpkh(self) -> bytes:
        return script.script_p2wpkh(self.pubkey_hash)

    @property
    def script_p2sh_p2wpkh(self) -> bytes:
        return script.script_p2sh(hash160(self.redeem_p2wpkh))

    def address(self, addrtype: str, params) -> str:
        if addrtype == ADDRTYPE_LEGACY:
            return b58encode_check(
                bytes([params.base58_pubkey_address]) + self.pubkey_hash)
        if addrtype == ADDRTYPE_P2SH_SEGWIT:
            return b58encode_check(
                bytes([params.base58_script_address])
                + hash160(self.redeem_p2wpkh))
        if addrtype == ADDRTYPE_BECH32:
            return encode_segwit_address(params.bech32_hrp, 0,
                                         self.pubkey_hash)
        if addrtype == ADDRTYPE_TAPROOT:
            return encode_segwit_address(
                params.bech32_hrp, 1, _p2tr_program_from_pubkey(self.pubkey))
        raise ValueError(f"unknown address type {addrtype}")

    def scripts(self):
        """All scriptPubKeys this key can spend."""
        return (self.script_p2pkh, self.script_p2wpkh,
                self.script_p2sh_p2wpkh,
                _p2tr_script_from_pubkey(self.pubkey))


class WalletLocked(Exception):
    pass


class Wallet:
    def __init__(self, params=None, path: str | None = None):
        self.params = params or constants.MAINNET
        self.path = path
        self.keys: list[WalletKey] = []          # plaintext keys (unencrypted)
        self.encrypted_keys: list[dict] = []     # {"pubkey","crypted"}
        self.encrypted = False
        self._salt = b""
        self._rounds = 25000
        self._kdf = 1
        self._mkey = b""                          # encrypted master key
        self._master = None                       # unlocked master key
        self._unlocked: list[WalletKey] = []      # decrypted keys in memory
        self._unlock_until = 0
        self.pq_keys: list[dict] = []             # [{"pubkey","sk"(,"secp")}]
        self.encrypted_pq: list[dict] = []        # [{"pubkey","crypted"}]
        self._unlocked_pq: list[dict] = []
        self.hd_seed = None                        # BIP32 seed (if HD wallet)
        self.hd_mnemonic = None                    # BIP39 sentence (if any)
        self.hd_index = 0                          # next derivation index
        if path and os.path.exists(path):
            self._load()

    # -- encryption state -------------------------------------------------------
    def is_encrypted(self) -> bool:
        return self.encrypted

    def is_locked(self) -> bool:
        if not self.encrypted:
            return False
        return self.unlock_remaining() <= 0

    def unlock_remaining(self) -> int:
        import time as _t
        if not (self._unlocked or self._unlocked_pq):
            return 0
        return max(0, int(self._unlock_until - _t.time()))

    def _active_keys(self) -> list:
        """Keys usable for spending/signing right now."""
        if not self.encrypted:
            return self.keys
        if self.is_locked():
            raise WalletLocked("wallet is locked (use walletpassphrase)")
        return self._unlocked

    def all_key_records(self) -> list:
        """All known key objects (for balance/address listing)."""
        return self._unlocked if self.encrypted else self.keys

    # -- persistence --------------------------------------------------------------
    def _load(self) -> None:
        with open(self.path) as f:
            data = json.load(f)
        if data.get("encrypted"):
            self.encrypted = True
            self._salt = bytes.fromhex(data["salt"])
            self._rounds = data["rounds"]
            self._kdf = data.get("kdf", 1)   # 1=sha512-iter, 2=argon2id
            self._mkey = bytes.fromhex(data["mkey"])
            self.encrypted_keys = [
                {"pubkey": bytes.fromhex(e["pubkey"]),
                 "crypted": bytes.fromhex(e["crypted"])}
                for e in data["keys"]]
            self.encrypted_pq = [
                {"pubkey": bytes.fromhex(e["pubkey"]),
                 "crypted": bytes.fromhex(e["crypted"]),
                 "secp": bytes.fromhex(e["secp"]) if e.get("secp") else None}
                for e in data.get("pqkeys", [])]
            if data.get("hd_seed_crypted"):
                self._hd_seed_crypted = bytes.fromhex(data["hd_seed_crypted"])
            self.hd_mnemonic = None
            return
        if data.get("hd_seed"):
            self.hd_seed = bytes.fromhex(data["hd_seed"])
            self.hd_mnemonic = data.get("hd_mnemonic")
            self.hd_index = data.get("hd_index", 0)
        for wif in data.get("keys", []):
            priv, comp = wif_decode(wif, self.params)
            self.keys.append(WalletKey(priv, comp))
        for e in data.get("pqkeys", []):
            rec = {"pubkey": bytes.fromhex(e["pubkey"]),
                   "sk": bytes.fromhex(e["sk"])}
            if e.get("secp"):
                rec["secp"] = bytes.fromhex(e["secp"])
            self.pq_keys.append(rec)
        if self.hd_seed:
            self.ensure_upgrade_keys()

    def save(self) -> None:
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        if self.encrypted:
            data = {
                "version": 1, "encrypted": True,
                "salt": self._salt.hex(), "rounds": self._rounds,
                "kdf": getattr(self, "_kdf", 1),
                "mkey": self._mkey.hex(),
                "keys": [{"pubkey": e["pubkey"].hex(),
                          "crypted": e["crypted"].hex()}
                         for e in self.encrypted_keys],
            }
            if self.encrypted_pq:
                data["pqkeys"] = [
                    {"pubkey": e["pubkey"].hex(),
                     "crypted": e["crypted"].hex(),
                     **({"secp": e["secp"].hex()} if e.get("secp") else {})}
                    for e in self.encrypted_pq]
            if getattr(self, "_hd_seed_crypted", None):
                data["hd_seed_crypted"] = self._hd_seed_crypted.hex()
        else:
            data = {"keys": [wif_encode(k.priv, self.params, k.compressed)
                             for k in self.keys]}
            if self.pq_keys:
                data["pqkeys"] = [
                    {"pubkey": r["pubkey"].hex(), "sk": r["sk"].hex(),
                     **({"secp": r["secp"].hex()} if r.get("secp") else {})}
                    for r in self.pq_keys]
            if self.hd_seed is not None:
                data["hd_seed"] = self.hd_seed.hex()
                data["hd_index"] = self.hd_index
                if self.hd_mnemonic:
                    data["hd_mnemonic"] = self.hd_mnemonic
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        try:
            os.chmod(tmp, 0o600)   # private keys: owner-only file
        except OSError:
            pass
        os.replace(tmp, self.path)

    # -- encryption ops (Bitcoin: encryptwallet/walletpassphrase/walletlock) --------
    def _derive(self, passphrase: str):
        """Versioned KDF: v2 = Argon2id (memory-hard), v1 = iterated SHA512."""
        from . import aes
        if getattr(self, "_kdf", 1) >= 2:
            return aes.derive_key_iv_argon2(passphrase.encode(), self._salt)
        return aes.derive_key_iv(passphrase.encode(), self._salt,
                                 self._rounds)

    def encrypt(self, passphrase: str) -> None:
        """encryptwallet: encrypts all keys and rewrites the wallet file."""
        from . import aes
        import secrets
        if self.encrypted:
            raise ValueError("wallet already encrypted")
        try:
            from argon2.low_level import hash_secret_raw  # noqa: F401
            self._kdf = 2
        except ImportError:
            self._kdf = 1
        self._salt = secrets.token_bytes(16 if self._kdf >= 2 else 8)
        kek, iv = self._derive(passphrase)
        master = secrets.token_bytes(32)
        self._mkey = aes.cbc_encrypt(_seal(master), kek, iv)
        enc_keys = []
        for k in self.keys:
            ivk = _iv_for(k.pubkey)
            enc_keys.append({"pubkey": k.pubkey,
                             "crypted": aes.cbc_encrypt(
                                 k.priv.to_bytes(32, "big"), master, ivk)})
        enc_pq = []
        for r in self.pq_keys:
            ivk = _iv_for(r["pubkey"])
            enc_pq.append({
                "pubkey": r["pubkey"],
                "crypted": aes.cbc_encrypt(r["sk"], master, ivk),
                "secp": r.get("secp")})
        if self.hd_seed:
            self._hd_seed_crypted = aes.cbc_encrypt(
                self.hd_seed, master, _iv_for(b"ALPHA-HD-SEED"))
            self.hd_seed = None
        self._master = master
        self._unlocked = self.keys
        self.encrypted_keys = enc_keys
        self.encrypted_pq = enc_pq
        self.keys = []
        self.pq_keys = []
        self._unlocked_pq = []
        self.encrypted = True
        self._unlock_until = 0  # locked until walletpassphrase
        self._unlocked = []     # encryptwallet leaves it locked (like Core)
        self._master = None
        self.save()

    def unlock(self, passphrase: str, timeout: int = 60) -> None:
        """walletpassphrase: decrypt keys into memory for `timeout` seconds."""
        import time as _t
        from . import aes
        if not self.encrypted:
            raise ValueError("wallet is not encrypted")
        kek, iv = self._derive(passphrase)
        try:
            master = _open_master(aes.cbc_decrypt(self._mkey, kek, iv))
            keys = []
            for e in self.encrypted_keys:
                priv = int.from_bytes(
                    aes.cbc_decrypt(e["crypted"], master,
                                    _iv_for(e["pubkey"])), "big")
                k = WalletKey(priv, len(e["pubkey"]) == 33)
                if k.pubkey != e["pubkey"]:
                    raise ValueError("bad passphrase")
                keys.append(k)
            pq = []
            for e in self.encrypted_pq:
                sk = aes.cbc_decrypt(e["crypted"], master,
                                     _iv_for(e["pubkey"]))
                rec = {"pubkey": e["pubkey"], "sk": sk,
                       "secp": e.get("secp")}
                pq.append(rec)
        except (ValueError, IndexError):
            raise ValueError("bad passphrase")
        self._master = master
        self._unlocked = keys
        self._unlocked_pq = pq
        self._unlock_until = _t.time() + timeout
        if getattr(self, "_hd_seed_crypted", None):
            self.hd_seed = aes.cbc_decrypt(
                self._hd_seed_crypted, master, _iv_for(b"ALPHA-HD-SEED"))
            self.ensure_upgrade_keys()
            self.save()

    def lock(self) -> None:
        """walletlock: purge decrypted keys from memory."""
        self._master = None
        self._unlocked = []
        self._unlocked_pq = []
        self._unlock_until = 0
        if self.encrypted:
            self.hd_seed = None

    def change_passphrase(self, old: str, new: str) -> None:
        """walletpassphrasechange: re-encrypt the master key."""
        from . import aes
        if not self.encrypted:
            raise ValueError("wallet is not encrypted")
        if self.is_locked():
            self.unlock(old, 60)
        else:
            # verify the old passphrase even while unlocked
            kek, iv = self._derive(old)
            if _open_master(aes.cbc_decrypt(self._mkey, kek, iv)) != self._master:
                raise ValueError("bad passphrase")
        import secrets
        keep_kdf = self._kdf
        self._salt = secrets.token_bytes(16 if keep_kdf >= 2 else 8)
        kek, iv = self._derive(new)
        self._mkey = aes.cbc_encrypt(_seal(self._master), kek, iv)
        self.save()

    # -- keys / addresses -----------------------------------------------------
    def init_hd(self, seed: bytes | None = None) -> "HDKey":
        """Initialize BIP32 HD wallet. Returns the master xpub key."""
        from . import bip32
        import secrets
        self.hd_seed = seed or secrets.token_bytes(32)
        self.hd_mnemonic = None
        self.hd_index = 0
        self.save()
        return bip32.HDKey.from_seed(self.hd_seed)

    def init_hd_mnemonic(self, words: str,
                         passphrase: str = "") -> "HDKey":
        """Initialize HD wallet from a BIP39 recovery phrase.

        The phrase is checksum-verified, converted to its BIP32 seed
        (PBKDF2-HMAC-SHA512, optional passphrase = "25th word"), and the
        normalized sentence is stored so it can be exported again —
        same protection level as hd_seed (never logged, file is 0600).
        """
        from . import bip39, bip32
        entropy = bip39.mnemonic_to_entropy(words)   # raises on bad checksum
        normalized = bip39.entropy_to_mnemonic(entropy)
        seed = bip32.seed_from_mnemonic(normalized, passphrase)
        self.hd_seed = seed
        self.hd_mnemonic = normalized
        self.hd_index = 0
        self.ensure_upgrade_keys()
        self.save()
        return bip32.HDKey.from_seed(seed)

    def ensure_upgrade_keys(self):
        """Keep the old BIP84 key and add BIP86 + hybrid ML-DSA keys.

        Old addresses stay spendable. The hybrid key is derived from the
        same seed, so the 12 words restore it.
        """
        from . import bip32, pqc
        if not self.hd_seed:
            return None
        root = bip32.HDKey.from_seed(self.hd_seed)
        added = []
        held = self._unlocked if self.encrypted else self.keys
        if self.encrypted and self.is_locked():
            return None
        for path in ("m/84'/0'/0'/0/0", "m/86'/0'/0'/0/0"):
            node = root.derive(path)
            if not any(k.priv == node.priv for k in held):
                wk = WalletKey(node.priv, True)
                if self.encrypted:
                    from . import aes
                    self.encrypted_keys.append({
                        "pubkey": wk.pubkey,
                        "crypted": aes.cbc_encrypt(
                            wk.priv.to_bytes(32, "big"), self._master,
                            _iv_for(wk.pubkey))})
                    self._unlocked.append(wk)
                else:
                    self.keys.append(wk)
                added.append(path)
        pq_seed = hashlib.sha256(b"ALPHA-MLDSA-65-v1" + self.hd_seed).digest()
        pqpk, pqsk = pqc.pq_keygen_from_seed(pq_seed)
        hybrid_priv = root.derive("m/86'/0'/0'/0/0").priv
        hybrid_pub = WalletKey(hybrid_priv, True).pubkey
        existing = [r for r in self._active_pq() if r.get("pubkey") == pqpk]
        if not existing:
            self._store_pq({"pubkey": pqpk, "sk": pqsk, "secp": hybrid_pub})
        return {
            "bip84": WalletKey(root.derive("m/84'/0'/0'/0/0").priv, True).address(
                ADDRTYPE_BECH32, self.params),
            "bip86": WalletKey(hybrid_priv, True).address(
                ADDRTYPE_TAPROOT, self.params),
            "hybrid": script.extract_destination(
                script.script_p2pq(pqpk, secp_pubkey=hybrid_pub), self.params),
            "added": added,
        }

    def mnemonic(self) -> str | None:
        """The wallet's BIP39 recovery phrase, or None if not mnemonic-backed."""
        return self.hd_mnemonic

    def _hd_key(self) -> "HDKey | None":
        from . import bip32
        if self.hd_seed is None:
            return None
        return bip32.HDKey.from_seed(self.hd_seed)

    def new_key(self, compressed: bool = True) -> WalletKey:
        # HD wallet: derive m/0'/0'/i chain (external addresses)
        if self.hd_seed is not None and not self.encrypted:
            node = self._hd_key().derive(f"m/0'/0'/{self.hd_index}")
            self.hd_index += 1
            k = WalletKey(node.priv, compressed)
            self.keys.append(k)
            self.save()
            return k
        if self.encrypted:
            if self.is_locked():
                raise WalletLocked("wallet is locked")
            from . import aes
            k = WalletKey(crypto.generate_privkey(), compressed)
            self.encrypted_keys.append({
                "pubkey": k.pubkey,
                "crypted": aes.cbc_encrypt(
                    k.priv.to_bytes(32, "big"), self._master,
                    _iv_for(k.pubkey))})
            self._unlocked.append(k)
            self.save()
            return k
        k = WalletKey(crypto.generate_privkey(), compressed)
        self.keys.append(k)
        self.save()
        return k

    def import_wif(self, wif: str) -> WalletKey:
        priv, comp = wif_decode(wif, self.params)
        if any(k.priv == priv for k in self.all_key_records()):
            raise ValueError("key already in wallet")
        if self.encrypted:
            if self.is_locked():
                raise WalletLocked("wallet is locked")
            from . import aes
            k = WalletKey(priv, comp)
            self.encrypted_keys.append({
                "pubkey": k.pubkey,
                "crypted": aes.cbc_encrypt(
                    priv.to_bytes(32, "big"), self._master,
                    _iv_for(k.pubkey))})
            self._unlocked.append(k)
            self.save()
            return k
        k = WalletKey(priv, comp)
        self.keys.append(k)
        self.save()
        return k

    def export_wif(self, address: str) -> str:
        k = self._key_for_address(address)
        if k is None:
            raise ValueError("address not in wallet")
        return wif_encode(k.priv, self.params, k.compressed)

    def new_address(self, addrtype: str = ADDRTYPE_BECH32) -> str:
        """Generate a fresh key and return its address (like getnewaddress)."""
        if addrtype in ("hybrid", "pq", "quantum"):
            info = self.ensure_upgrade_keys()
            if not info:
                addr, _spk = self.new_pq_address()
                return addr
            return info["hybrid"]
        if addrtype in ("taproot", "bip86", ADDRTYPE_TAPROOT):
            info = self.ensure_upgrade_keys()
            if info:
                return info["bip86"]
        return self.new_key().address(addrtype, self.params)

    def _watched_scripts(self):
        """script -> WalletKey|None map for ALL watched addresses.

        For encrypted+locked wallets the key is None (balance still shows,
        spending raises WalletLocked) -- mirrors bitcoind behavior.
        """
        out = {}
        if self.encrypted:
            unlocked = {k.pubkey: k for k in self._unlocked}
            for e in self.encrypted_keys:
                pub = e["pubkey"]
                for spk in _scripts_for_pubkey(pub):
                    out[spk] = unlocked.get(pub)
        else:
            for k in self.keys:
                for spk in k.scripts():
                    out[spk] = k
        if self.encrypted and self.is_locked():
            for rec in self.encrypted_pq:
                spk = script.script_p2pq(
                    rec["pubkey"], secp_pubkey=rec.get("secp"))
                out[spk] = None
        else:
            for rec in self._active_pq():
                spk = script.script_p2pq(
                    rec["pubkey"], secp_pubkey=rec.get("secp"))
                out[spk] = rec
        return out

    def addresses(self):
        out = []
        for k in self.all_key_records():
            for t in (ADDRTYPE_LEGACY, ADDRTYPE_P2SH_SEGWIT,
                      ADDRTYPE_BECH32, ADDRTYPE_TAPROOT):
                out.append(k.address(t, self.params))
        if not out and self.encrypted:
            # locked: derive addresses from stored pubkeys
            for e in self.encrypted_keys:
                pub = e["pubkey"]
                h = hash160(pub)
                redeem = script.script_p2wpkh(h)
                out.append(b58encode_check(
                    bytes([self.params.base58_pubkey_address]) + h))
                out.append(b58encode_check(
                    bytes([self.params.base58_script_address])
                    + hash160(redeem)))
                out.append(encode_segwit_address(
                    self.params.bech32_hrp, 0, h))
        for rec in (self.encrypted_pq if self.encrypted else self.pq_keys):
            out.append(script.extract_destination(
                script.script_p2pq(rec["pubkey"], secp_pubkey=rec.get("secp")),
                self.params))
        return out

    # -- post-quantum (ML-DSA) keys ---------------------------------------------
    def _store_pq(self, rec: dict) -> None:
        """Persist a PQ key record on the right list for this wallet mode.

        Unencrypted: pq_keys -> "pqkeys" in wallet.json.
        Encrypted+unlocked: encrypt sk under the master key into
        encrypted_pq AND mirror plaintext into _unlocked_pq (save() only
        serializes encrypted_pq — appending to pq_keys would silently
        drop the key on disk).
        """
        if not self.encrypted:
            self.pq_keys.append(rec)
        else:
            if self.is_locked():
                raise WalletLocked("wallet is locked (use walletpassphrase)")
            from . import aes
            self.encrypted_pq.append({
                "pubkey": rec["pubkey"],
                "crypted": aes.cbc_encrypt(rec["sk"], self._master,
                                           _iv_for(rec["pubkey"])),
                "secp": rec.get("secp")})
            self._unlocked_pq.append(rec)
        self.save()

    def new_pq_key(self):
        """Bare ML-DSA-65 keypair -> (pq_pk, pq_sk), stored in the wallet.
        Used for validator PQ bindings (OP_REGISTER_PQ) — no address."""
        from . import pqc
        if not pqc.pq_available():
            raise RuntimeError("pqcrypto not installed — "
                               "PQ keys unavailable on this node")
        pqpk, pqsk = pqc.pq_keygen()
        rec = {"pubkey": pqpk, "sk": pqsk}
        self._store_pq(rec)
        return pqpk, pqsk

    def _active_pq(self):
        if not self.encrypted:
            return self.pq_keys
        if self.is_locked():
            raise WalletLocked("wallet is locked (use walletpassphrase)")
        return self._unlocked_pq

    def _key_by_pubkey(self, pubkey: bytes) -> WalletKey | None:
        for k in self._active_keys():
            if k.pubkey == pubkey:
                return k
        return None

    def new_pq_address(self, secp_key: WalletKey | None = None):
        """Create an ML-DSA-65 keypair -> (address, scriptPubKey).

        Pass a WalletKey for a HYBRID output (spend needs BOTH the
        secp256k1 and ML-DSA signatures — quantum attacker must break
        both); omit for a pure post-quantum output.
        """
        from . import pqc
        if not pqc.pq_available():
            raise RuntimeError("pqcrypto not installed — "
                               "PQ keys unavailable on this node")
        pqpk, pqsk = pqc.pq_keygen()
        secp_pub = secp_key.pubkey if secp_key is not None else None
        rec = {"pubkey": pqpk, "sk": pqsk}
        if secp_pub is not None:
            rec["secp"] = secp_pub
        spk = script.script_p2pq(pqpk, secp_pubkey=secp_pub)
        self._store_pq(rec)
        return script.extract_destination(spk, self.params), spk

    def pq_addresses(self):
        out = []
        for i, r in enumerate(self._active_pq()):
            secp = r.get("secp")
            spk = script.script_p2pq(r["pubkey"], secp_pubkey=secp)
            out.append({"index": i, "hybrid": secp is not None,
                        "address": script.extract_destination(
                            spk, self.params)})
        return out

    def sign_pq_input(self, index: int, tx, n_in: int, prevouts: dict):
        """Witness [sig, keys] spending pq_keys[index]'s output."""
        from . import pqc
        recs = self._active_pq()
        if not (0 <= index < len(recs)):
            raise IndexError("no such PQ key")
        rec = recs[index]
        sigh = tx.signature_hash_v1(
            n_in, prevouts["amounts"], prevouts["spks"], SIGHASH_ALL)
        if rec.get("secp"):
            wk = self._key_by_pubkey(rec["secp"])
            if wk is None:
                raise WalletLocked("hybrid PQ key needs its secp256k1 "
                                   "key unlocked in this wallet")
            return [pqc.hybrid_sign(wk.priv, rec["sk"], sigh),
                    rec["secp"] + rec["pubkey"]]
        return [pqc.pq_sign(rec["sk"], sigh), rec["pubkey"]]

    def _key_for_address(self, address: str) -> WalletKey | None:
        for k in self._active_keys():
            for t in (ADDRTYPE_LEGACY, ADDRTYPE_P2SH_SEGWIT,
                      ADDRTYPE_BECH32, ADDRTYPE_TAPROOT):
                if k.address(t, self.params) == address:
                    return k
        # fall back: maybe locked but address is ours
        if self.encrypted:
            for e in self.encrypted_keys:
                pub = e["pubkey"]
                h = hash160(pub)
                if address in (
                        b58encode_check(
                            bytes([self.params.base58_pubkey_address]) + h),
                        b58encode_check(
                            bytes([self.params.base58_script_address])
                            + hash160(script.script_p2wpkh(h))),
                        encode_segwit_address(
                            self.params.bech32_hrp, 0, h)):
                    raise WalletLocked("wallet is locked")
        return None

    def _key_for_script(self, spk: bytes) -> WalletKey | None:
        watched = self._watched_scripts()
        if spk in watched:
            return watched[spk]
        from . import minerlock
        parsed = minerlock.parse_lock_spk(spk)
        if parsed is None:
            return None
        _unlock, owner = parsed
        if len(owner) == 32:
            for rec in self._active_pq():
                spk_pq = script.script_p2pq(
                    rec["pubkey"], secp_pubkey=rec.get("secp"))
                if minerlock.owner_from_payout_script(spk_pq) == owner:
                    return rec
            return None
        for key in self.all_key_records():
            if getattr(key, "pubkey_hash", None) == owner:
                return key
        return None

    # -- balance / utxos ------------------------------------------------------
    @staticmethod
    def _input_weight(u) -> int:
        script_pubkey = u["script"]
        if script_pubkey[:1] == b"\x52":
            return 1600 * 4
        key = u.get("key")
        if key is not None and not isinstance(key, dict) and script_pubkey == key.script_p2pkh:
            return 148 * 4
        from . import minerlock
        parsed_lock = minerlock.parse_lock_spk(script_pubkey)
        if parsed_lock is not None:
            return 1600 * 4 if len(parsed_lock[1]) == 32 else 180 * 4
        return 68 * 4

    def list_unspent(self, chain, min_conf: int = 0) -> list:
        """All UTXOs owned by this wallet on the active chain."""
        tip_height = chain.height
        watched = self._watched_scripts()
        out = []
        from . import minerlock
        for (txid, n), coin in chain.utxo.items():
            spk = coin.txout.script_pubkey
            if spk in watched:
                key = watched[spk]
            else:
                parsed = minerlock.parse_lock_spk(spk)
                if parsed is None:
                    continue
                key = self._key_for_script(spk)
                if key is None:
                    continue
                # Still locked: keep it out of ordinary spends.
                if tip_height < parsed[0]:
                    continue
            conf = tip_height - coin.height + 1 if coin.height >= 0 else 0
            if coin.height < 0:
                conf = 0
            if conf < min_conf:
                continue
            # coinbase outputs need > coinbase_maturity confirmations
            if coin.is_coinbase and conf <= self.params.coinbase_maturity:
                continue
            out.append({
                "txid": txid,
                "vout": n,
                "value": coin.txout.value,
                "script": coin.txout.script_pubkey,
                "key": key,
                "confirmations": conf,
                "coinbase": coin.is_coinbase,
            })
        return out

    def balance(self, chain, min_conf: int = 1) -> int:
        return sum(u["value"] for u in self.list_unspent(chain, min_conf))

    # -- transaction creation --------------------------------------------------
    def create_transaction(self, chain, outputs: list, fee_rate: int = 1,
                           change_addrtype: str = ADDRTYPE_BECH32,
                           first_input_script: bytes | None = None,
                           change_address: str | None = None,
                           change_script: bytes | None = None,
                           mempool=None,
                           max_weight: int | None = None,
                           allow_partial: bool = False,
                           exclude: set | None = None) -> Transaction:
        """outputs: list of (script_pubkey, value) or (address, value).

        Coin selection: largest confirmed UTXOs first. Change returns to a
        fresh wallet output of `change_addrtype`. If `first_input_script` is
        given, the first input is forced to spend one of its outputs (needed
        for token ops where the sender's address carries meaning).
        """
        parsed = []
        total_out = 0
        for dest, value in outputs:
            spk = (dest if isinstance(dest, bytes)
                   else script.script_for_address(dest, self.params))
            if value < 0 or value > constants.MAX_MONEY:
                raise ValueError("bad output value")
            parsed.append(TxOut(value, spk))
            total_out += value

        candidates = self.list_unspent(chain, min_conf=1)
        skip = set(exclude or ())
        if mempool is not None:
            candidates = [u for u in candidates
                          if not mempool.is_spent((u["txid"], u["vout"]))
                          and (u["txid"], u["vout"]) not in skip]
        elif skip:
            candidates = [u for u in candidates
                          if (u["txid"], u["vout"]) not in skip]
        selected = []
        if first_input_script is not None:
            forced = next((u for u in candidates
                           if u["script"] == first_input_script), None)
            if forced is None:
                raise ValueError("no spendable output at that address")
            selected.append(forced)
            candidates.remove(forced)
        candidates.sort(key=lambda u: u["value"], reverse=True)

        cap = constants.MAX_TX_WEIGHT if max_weight is None else max_weight
        in_sum = sum(u["value"] for u in selected)
        # rough size: overhead + ~148/in legacy or ~68/in segwit + ~34/out
        est_weight = 40 + len(parsed) * 34 * 4
        for u in selected:
            est_weight += self._input_weight(u)
        for u in candidates:
            est_fee = (est_weight + 3) // 4 * fee_rate
            if in_sum >= total_out + est_fee:
                break
            next_weight = est_weight + self._input_weight(u)
            if next_weight > cap:
                break
            selected.append(u)
            in_sum += u["value"]
            est_weight = next_weight
        est_fee = (est_weight + 3) // 4 * fee_rate
        if in_sum < total_out + est_fee:
            if not (allow_partial and len(parsed) == 1):
                raise ValueError("insufficient funds")
            pay = in_sum - est_fee
            if pay < 546:
                raise ValueError("insufficient funds")
            parsed[0] = TxOut(pay, parsed[0].script_pubkey)
            total_out = pay
        change = in_sum - total_out - est_fee
        if change > 546:  # dust limit (~P2PKH dust threshold)
            change_key = next((k for k in self.all_key_records()), None)
            if change_key is None:
                raise WalletLocked("no change key available")
            if change_script is not None:
                change_spk = change_script
            elif change_address is not None:
                change_spk = script.script_for_address(change_address,
                                                       self.params)
            elif change_addrtype == ADDRTYPE_TAPROOT:
                change_spk = _p2tr_script_from_pubkey(change_key.pubkey)
            else:
                change_spk = getattr(change_key, {
                    ADDRTYPE_LEGACY: "script_p2pkh",
                    ADDRTYPE_P2SH_SEGWIT: "script_p2sh_p2wpkh",
                    ADDRTYPE_BECH32: "script_p2wpkh",
                }[change_addrtype])
            parsed.append(TxOut(change, change_spk))
        else:
            # dust change goes to the miner as extra fee
            pass

        from . import minerlock
        custody_pkhs = set()
        for u in selected:
            if minerlock.is_custody_spk(u["script"]):
                parsed_lock = minerlock.parse_lock_spk(u["script"])
                if parsed_lock is not None:
                    custody_pkhs.add(parsed_lock[1])
        if custody_pkhs and minerlock.active(self.params, chain.height + 1):
            unlock = minerlock.unlock_height(chain.height + 1, self.params) + 12
            rewritten = []
            for txo in parsed:
                typ, _ = script.solver(txo.script_pubkey)
                if typ == script.TX_NULL_DATA:
                    rewritten.append(txo)
                    continue
                existing = minerlock.parse_lock_spk(txo.script_pubkey)
                if existing is not None:
                    pkh = existing[1]
                else:
                    pkh = minerlock.owner_from_payout_script(txo.script_pubkey)
                if pkh is None:
                    raise ValueError("custody spend needs a lockable payout")
                if pkh in custody_pkhs:
                    spk = minerlock.custody_spk(unlock, pkh)
                else:
                    spk = minerlock.lock_spk(unlock, pkh)
                rewritten.append(TxOut(txo.value, spk))
            parsed = rewritten
            est_weight = 40 + len(parsed) * 48 * 4
            for u in selected:
                est_weight += self._input_weight(u)
            need = (est_weight + 3) // 4 * fee_rate
            paid = sum(o.value for o in parsed)
            extra = paid + need - in_sum
            if extra > 0:
                if parsed and parsed[-1].value - extra > 546:
                    last = parsed[-1]
                    parsed[-1] = TxOut(last.value - extra, last.script_pubkey)
                else:
                    raise ValueError("insufficient funds")

        tx = Transaction(
            version=constants.TX_VERSION,
            vin=[TxIn(prevout=OutPoint(u["txid"], u["vout"]),
                      sequence=constants.SEQUENCE_FINAL)
                 for u in selected],
            vout=parsed,
            locktime=0,
        )
        from . import minerlock
        unlocks = []
        for i, u in enumerate(selected):
            parsed = minerlock.parse_lock_spk(u["script"])
            if parsed is not None:
                unlocks.append(parsed[0])
                tx.vin[i].sequence = 0xFFFFFFFE
        if unlocks:
            tx.locktime = max(unlocks)
        if any(u["key"] is None for u in selected):
            raise WalletLocked("wallet is locked (use walletpassphrase)")
        self.sign(tx, [u["script"] for u in selected],
                  [u["value"] for u in selected],
                  [u["key"] for u in selected])
        return tx

    def sign(self, tx: Transaction, prev_scripts: list, values: list,
             keys: list) -> None:
        """Sign all inputs of `tx` with the matching wallet keys."""
        all_prevouts = {"amounts": list(values), "spks": list(prev_scripts)}
        for i in range(len(tx.vin)):
            key = keys[i]
            if isinstance(key, dict):
                tx.vin[i].witness = self._sign_pq_record(
                    key, tx, i, all_prevouts)
                tx.vin[i].script_sig = b""
            else:
                self.sign_input(tx, i, prev_scripts[i], values[i], key,
                                all_prevouts)

    def _sign_pq_record(self, rec, tx, n_in, prevouts):
        from . import pqc
        sigh = tx.signature_hash_v1(
            n_in, prevouts["amounts"], prevouts["spks"], SIGHASH_ALL)
        if rec.get("secp"):
            wk = self._key_by_pubkey(rec["secp"])
            if wk is None:
                raise WalletLocked("hybrid PQ key needs its secp256k1 "
                                   "key unlocked in this wallet")
            return [pqc.hybrid_sign(wk.priv, rec["sk"], sigh),
                    rec["secp"] + rec["pubkey"]]
        return [pqc.pq_sign(rec["sk"], sigh), rec["pubkey"]]

    @staticmethod
    def sign_input(tx: Transaction, i: int, spk: bytes, value: int,
                   key: WalletKey,
                   all_prevouts: dict | None = None) -> None:
        """Sign a single input (usable on partially-owned transactions)."""
        txin = tx.vin[i]
        from . import minerlock
        locked = minerlock.parse_lock_spk(spk)
        if locked is not None:
            if len(locked[1]) != 20 or key.pubkey_hash != locked[1]:
                raise ValueError("key does not own this miner-lock output")
            sighash = tx.signature_hash(spk, i, SIGHASH_ALL)
            sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
            txin.script_sig = (script.push_data(sig)
                               + script.push_data(key.pubkey))
            return
        typ, data = script.solver(spk)
        if typ == script.TX_PUBKEYHASH:
            if key.pubkey_hash != data:
                raise ValueError("key does not own this P2PKH output")
            sighash = tx.signature_hash(spk, i, SIGHASH_ALL)
            sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
            txin.script_sig = (script.push_data(sig)
                               + script.push_data(key.pubkey))
        elif typ == script.TX_PUBKEY:
            if key.pubkey != data:
                raise ValueError("key does not own this P2PK output")
            sighash = tx.signature_hash(spk, i, SIGHASH_ALL)
            sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
            txin.script_sig = script.push_data(sig)
        elif typ == script.TX_WITNESS_V0_KEYHASH:
            if key.pubkey_hash != data:
                raise ValueError("key does not own this P2WPKH output")
            code = script.script_p2pkh(data)
            sighash = tx.signature_hash_v0(code, i, value, SIGHASH_ALL)
            sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
            txin.witness = [sig, key.pubkey]
            txin.script_sig = b""
        elif typ == script.TX_WITNESS_V1_TAPROOT:
            from . import schnorr
            tweaked = schnorr.taproot_tweak(key.priv)
            if schnorr.xonly_pubkey(tweaked) != data:
                raise ValueError("key does not own this P2TR output")
            if all_prevouts is None:
                all_prevouts = {"amounts": [value], "spks": [spk]}
            sighash = tx.signature_hash_v1(
                i, all_prevouts["amounts"], all_prevouts["spks"], 0x00)
            txin.witness = [schnorr.schnorr_sign(sighash, tweaked)]
            txin.script_sig = b""
        elif typ == script.TX_SCRIPTHASH:
            # P2SH-wrapped P2WPKH
            redeem = key.redeem_p2wpkh
            if script.script_p2sh(hash160(redeem)) != spk:
                raise ValueError("unsupported P2SH redeem script")
            code = script.script_p2pkh(key.pubkey_hash)
            sighash = tx.signature_hash_v0(code, i, value, SIGHASH_ALL)
            sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
            txin.witness = [sig, key.pubkey]
            txin.script_sig = script.push_data(redeem)
        else:
            raise ValueError(f"wallet cannot sign script type {typ}")

    # -- convenience ------------------------------------------------------------
    def create_send_transactions(self, chain, address: str, value: int,
                                 fee_rate: int = 1, mempool=None) -> list:
        """Build one or more standard-weight txs that together pay `value`.

        A large payment from many small coins is split so each transaction
        stays inside MAX_TX_WEIGHT. Chunks spend distinct confirmed coins,
        so they can sit in the mempool together and confirm in the next
        blocks instead of waiting on a parent chain.
        """
        dest = script.script_for_address(address, self.params)
        remaining = value
        txs = []
        exclude = set()
        for _ in range(5000):
            if remaining <= 0:
                break
            tx = self.create_transaction(
                chain, [(address, remaining)], fee_rate,
                mempool=mempool, allow_partial=True, exclude=exclude)
            paid = sum(o.value for o in tx.vout if o.script_pubkey == dest)
            if paid <= 0:
                raise ValueError("insufficient funds")
            txs.append(tx)
            remaining -= paid
            for txin in tx.vin:
                exclude.add(txin.prevout.key())
        if remaining > 0:
            raise ValueError("send requires too many transactions")
        return txs

    def send_to_address(self, chain, mempool, address: str, value: int,
                        fee_rate: int = 1) -> Transaction:
        txs = self.create_send_transactions(
            chain, address, value, fee_rate, mempool=mempool)
        if mempool is not None:
            for tx in txs:
                mempool.accept(tx)
        return txs[-1]

    # -- token / OP_RETURN transactions -------------------------------------------
    def create_token_op_tx(self, chain, payload: bytes,
                           signer_address: str,
                           recipient_address: str | None = None,
                           value: int = 546, fee_rate: int = 1) -> Transaction:
        """Build an ALP token transaction.

        Output 0 pays `value` sats to the recipient (the token "owner"); the
        ALP payload rides in an OP_RETURN output. The first input is forced
        to come from `signer_address` so the protocol sees that address as
        the sender/issuer.
        """
        signer_spk = script.script_for_address(signer_address, self.params)
        if recipient_address is None:
            recipient_spk = signer_spk
        else:
            recipient_spk = script.script_for_address(recipient_address,
                                                      self.params)
        outputs = [(recipient_spk, value),
                   (script.script_op_return(payload), 0)]
        return self.create_transaction(
            chain, outputs, fee_rate, first_input_script=signer_spk,
            change_address=signer_address)

    # -- signed messages (Bitcoin format) ------------------------------------------
    def sign_message(self, address: str, message: str) -> str:
        """Bitcoin-compatible compact signed message (base64, 65 bytes)."""
        key = self._key_for_address(address)
        if key is None:
            raise ValueError("address not in wallet")
        z = sha256d(ser_varstr(MESSAGE_PREFIX)
                    + ser_varstr(message.encode("utf-8")))
        r, s = crypto.ecdsa_sign(z, key.priv)
        pub = key.pubkey_point
        recid = next(i for i in range(4)
                     if crypto.ecdsa_recover(z, r, s, i) == pub)
        header = 27 + recid + (4 if key.compressed else 0)
        raw = bytes([header]) + r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return base64.b64encode(raw).decode()


def verify_message(address: str, signature_b64: str, message: str,
                   params) -> bool:
    """Verify a compact signed message against a P2PKH address."""
    try:
        raw = base64.b64decode(signature_b64)
        if len(raw) != 65:
            return False
        header = raw[0]
        if not 27 <= header <= 34:
            return False
        recid = (header - 27) & 3
        compressed = bool((header - 27) & 4)
        r = int.from_bytes(raw[1:33], "big")
        s = int.from_bytes(raw[33:65], "big")
        z = sha256d(ser_varstr(MESSAGE_PREFIX)
                    + ser_varstr(message.encode("utf-8")))
        q = crypto.ecdsa_recover(z, r, s, recid)
        if q is None:
            return False
        pubkey = crypto.serialize_pubkey(q, compressed)
        h = hash160(pubkey)
        # Accept both legacy P2PKH and native segwit P2WPKH destinations —
        # default wallet addresses are bech32, and a P2PKH-only check made
        # every sign->verify roundtrip fail for them.
        for spk in (script.script_p2pkh(h), script.script_p2wpkh(h)):
            if script.extract_destination(spk, params) == address:
                return True
        return False
    except (ValueError, IndexError):
        return False
