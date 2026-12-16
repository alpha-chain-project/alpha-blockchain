# WALLET_SECURITY_AUDIT.md — ALPHA Blockchain

Read-only. No keys, seeds, or secrets were accessed or exposed.

## 1. Wallet implementations

| Wallet | File | Crypto | Storage |
|---|---|---|---|
| Node wallet | `alpha/wallet.py` (~920 LOC) | BIP39 seed → BIP32 HD; **AES-256-GCM + Argon2id**; secp256k1 + PQ key support; descriptors, PSBT, miniscript-ish | `wallet.json` (gitignored datadir) |
| Web wallet | `website/wallet.html` + `website/js/*` | BIP39 → PBKDF2-SHA256 **310k** → AES-256-GCM | localStorage ciphertext — **keys never leave browser** |
| Mobile wallet | `mobile/src/` (Expo RN 0.74) | same 12-word seed as web; SecureStore | device keystore |
| CLI/ops | `alpha_wallet_gen.py`, `alpha_cli.py`, `multisig_setup.py` | same primitives | operator-managed |

All derive `alpha1…` addresses — one address for ALPHA + all tokens.

## 2. Key-handling verification

- ✅ **No key upload path exists** — web wallet signs locally and broadcasts raw tx; node wallet stays on host; mobile SecureStore
- ✅ Encrypted at rest in every implementation (AES-256-GCM; Argon2id for node wallet — memory-hard, good)
- ✅ Web KDF 310k PBKDF2 iterations — reasonable for browser constraint
- ✅ Recovery = standard BIP39 mnemonic; no proprietary backup format lock-in
- ✅ PQ keys supported in node wallet alongside secp256k1 (crypto-agility)
- ✅ Descriptors/PSBT/multisig for advanced custody

## 3. Threat model assessment

| Threat | Coverage | Notes |
|---|---|---|
| Server-side key theft | ✅ mitigated | no custodial path exists |
| XSS on wallet.html | 🟡 | vanilla JS, no framework CSP audit done — recommend CSP header + SRI on JS assets |
| Local file theft (node wallet) | ✅ | Argon2id+AES-GCM strong; depends on OS perms |
| Seed phishing | 🟡 | educational; no hardware-wallet integration |
| Mobile device theft | 🟡 | SecureStore + app lock; no biometric gate confirmed in code |
| PQ migration | ✅ | PQ key types present; hybrid script paths live |

## 4. Gaps / recommendations

| # | Item | Severity |
|---|---|---|
| 1 | Add CSP + SRI headers to website static serving | Medium |
| 2 | Mobile biometric/app-lock gate before signing | Medium |
| 3 | Optional passphrase (BIP39 25th word) support check in web wallet | Low |
| 4 | Wallet backup verification flow (confirm-mnemonic test) | Low |
| 5 | No hardware-wallet (Ledger/Trezor) integration — secp256k1 only external option would be manual | Info |
| 6 | Ensure `wallet.json`/`stratum.secret`/`mainnet_pool.key`/`miner-mainnet.env` never committed — verified gitignored ✅ | — |

## 5. Verdict

**Sound non-custodial design.** No server ever sees keys; encryption params are modern. Residual risks are client-side hardening (CSP, biometric gate), not architectural flaws.
