# Wallet Security Report — Alpha Blockchain (Phase 1 audit)

Scope: `alpha/wallet.py`, `alpha/bip32.py`, `alpha/aes.py`, `alpha/crypto.py`,
`alpha/psbt.py`, `alpha/descriptors.py`, RPC wallet methods, `website/wallet.html`,
`mobile/` (Expo app + `alphacrypto.js`, `store.js`).

**No wallet security test report exists yet.** Findings are static-review only.

---

## 1. What exists

- HD wallet (BIP32) with `hd_seed`, per-key WIFs, P2PKH/P2WPKH/P2TR address types.
- Optional AES-256-CBC encryption of `wallet.json` (`encryptwallet`,
  `walletpassphrase`, `walletlock`, `walletpassphrasechange`).
- WIF import/export, `sendtoaddress`, `sendmany`, `signmessage`/`verifymessage`
  (Bitcoin compact format, "Alpha Signed Message" prefix), `signrawtransactionwithwallet`,
  `createpsbt`/`walletcreatefundedpsbt`/`walletprocesspsbt`/`finalizepsbt`/`combinepsbt`/`decodepsbt`.
- Atomic-swap (HTLC) RPC helpers.
- Browser wallet page (`website/wallet.html`) and Expo mobile wallet.

## 2. Findings

| ID | Sev | Finding |
|---|---|---|
| WS-1 | **H** | **Seed-at-rest plaintext.** Unencrypted `wallet.json` stores `hd_seed` (the whole wallet) + every key's WIF in cleartext. Default = unencrypted. Steal datadir → total loss. Fix: encrypted-only persistence or watch-only mode. |
| WS-2 | **H** | **Custom crypto stack.** secp256k1, ECDSA/RFC6979, Schnorr, AES-256, RIPEMD160, base58/bech32 all hand-rolled (Python) and **re-implemented in JS** for web+mobile wallets. No external audit; a subtle bug = theft or invalid txs. Fix: audited libs (`coincurve`, `cryptography`, `argon2-cffi`; `@noble/*` on JS). |
| WS-3 | **H** | **Browser wallet risk.** `wallet.html` generates/stores seed phrases and signs txs in the browser with custom JS crypto. Browser storage (localStorage/IndexedDB) is exfiltratable by any XSS or malicious extension; custom crypto unvetted. Recommend: deprecate to watch-only + deep-link signing, or ship a hardened build with audited libs and explicit risk labeling. |
| WS-4 | **M** | **KDF deviation + no MAC.** `derive_key_iv` uses a custom iterated-SHA512 (comment wrongly claims bitcoind-compatible EVP_BytesToKey). No authentication tag → ciphertext malleable (mitigated by pubkey-check on decrypt, but still nonstandard). Fix: `argon2id`/`scrypt` + HMAC or AES-GCM via `cryptography`. |
| WS-5 | **M** | **HD wallet gaps.** Only external chain `m/0'/0'/i` derived — no change chain (privacy), no BIP39 wordlist in repo (mnemonic *import* helper exists; can't generate phrases), `bip39.js` empty file. Fix: full BIP39 + BIP44-style `m/84'/0'/0'/0/i` + `/1/i`. |
| WS-6 | **M** | **PSBT bug.** `prevout.n` AttributeError on non-witness UTXO path → crashes; multisig finalize paths untested. Fix + vectors. |
| WS-7 | **M** | **O(UTXO) wallet ops.** `list_unspent`, `balance`, `create_transaction` scan the entire UTXO set per call — slow at scale and a DoS amplifier via RPC. Fix: owned-script index. |
| WS-8 | **M** | **Fee/change UX.** Fee estimation is a weight heuristic, not mempool-driven; change threshold hardcoded (546); no replace-by-fee UI guidance; `sendtoaddress` accepts float `amount` → Decimal conversion path must be audited for rounding (uses `Decimal(str(amount))` in places — verify all paths use integer sats end-to-end). |
| WS-9 | **M** | **Mobile key storage fallback.** `store.js` falls back to **AsyncStorage (unencrypted)** if SecureStore unavailable — silent downgrade. Fix: fail closed or warn + re-auth gate. |
| WS-10 | **L** | **Tx-review gap.** Neither web nor mobile wallet has a mandatory "verify network/to/amount/fee/change before sign" screen per spec. RPC `sendtoaddress` does no preview. Add `walletcreatefundedpsbt`-style preview + explicit confirm payload. |
| WS-11 | **L** | **`dumpprivkey`/`export_wif` over RPC** — standard Bitcoin behavior, but with cookie-only auth any local process can exfiltrate keys. Mitigate via method ACL (M-4) + OS-level datadir perms. |
| WS-12 | **L** | **No hardware-wallet path.** Spec asks for evaluation — none exists. FUTURE. |
| WS-13 | **L** | `signrawtransactionwithwallet` resolves prevouts from chain+mempool and auto-picks keys — ensure it can't sign inputs for scripts the wallet doesn't fully own (it checks key match — verify multisig partial paths). |

## 3. Positive observations
- Encryption plumbing exists and is opt-in correct shape (CBC + random IV per write — verify IV freshness).
- Message signing uses a distinct prefix — no cross-protocol replay into Bitcoin-signed messages.
- Wallet never uploads keys; alphaweb/mobile call public read APIs only for balances.
- `walletpassphrase` uses timeout unlock (good); `WalletLocked` exception path exists in RPC.
- PSBT support exists (BIP174-ish) — foundation for hardware wallets later.

## 4. Required before mainnet
1. Replace crypto backend (WS-2) — **blocker**.
2. Eliminate plaintext seed persistence (WS-1) — **blocker**.
3. Decide web-wallet fate (WS-3) — recommend watch-only or hardened rewrite.
4. BIP39 + BIP44 derivation + change addresses (WS-5).
5. PSBT bug fix + multisig tests (WS-6).
6. Owned-UTXO index (WS-7), mempool fee estimation (WS-8).
7. Tx-review/confirm UX on all clients (WS-10).
8. Wallet-specific threat-model doc + adversarial tests (key-extraction, tampered
   wallet.json, wrong-network signing, fee manipulation, replay) — Phase 9.
