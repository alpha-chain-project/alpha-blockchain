# Alpha Blockchain — Project Audit

**Date:** 2026-11-22
**Scope:** Full repository inspection (`D:\test ok\blockchain`)
**Checkpoint:** Git initialized; baseline commit `bc6df75` ("Baseline checkpoint: pre-audit snapshot")
**Status:** Phase 1 complete — awaiting approval before any implementation changes.

---

## 1. What this codebase actually is

Alpha Blockchain is a **pure-Python, dependency-free reimplementation of Bitcoin** (~15,200 LOC) plus a large layer of OP_RETURN-indexed "meta-protocols" (tokens, DEX, AMM, escrow, lending, identity, Web3/NFT, AI oracles, enterprise, staking), a JSON-RPC interface, a static website + explorer, an Expo mobile wallet, CPU mining clients (RPC, getwork pool, stratum), and deployment scripts.

It is **not** a hybrid PoW+PoS chain today. It is PoW-only, economically identical to Bitcoin (50 ALPHA subsidy, 210,000-block halvings, 10-minute target, same retarget/limits constants, same genesis message and timestamp as Bitcoin). The requested 10 ALPHA / 120 s / 1,051,200-halving testnet parameter set is **not implemented**.

### Repository map

| Area | Files | Notes |
|---|---|---|
| Consensus core | `alpha/block.py`, `transaction.py`, `script.py`, `blockchain.py`, `constants.py`, `utils.py` | Bitcoin-derived; real UTXO set, chainwork fork choice, reorgs |
| Crypto | `alpha/crypto.py`, `schnorr.py`, `base58.py`, `bech32.py`, `hash.py`, `ripemd160.py`, `aes.py` | Hand-rolled secp256k1/ECDSA/Schnorr/AES — all custom |
| Chain state | `alpha/blockchain.py`, `mempool.py`, `miner.py`, `txindex.py`, `filters.py`, `merkleproof.py`, `descriptors.py` | SQLite txindex; BIP37/BIP158 filters; SPV proofs |
| Wallet | `alpha/wallet.py`, `bip32.py`, `psbt.py`, `hd.py` | AES-256-CBC encrypted wallet, HD keys, PSBT, Taproot |
| P2P | `alpha/net.py`, `node.py`, `tor.py` | Bitcoin-style 24-byte framing, headers-first, compact blocks, bloom, Tor |
| RPC | `alpha/rpc.py` (~2,500 lines) | ~150 methods incl. wallet, mining, all meta-protocols, REST endpoints |
| Meta-protocols | `alpha/tokens.py`, `dex.py`, `amm.py`, `escrow.py`, `identity.py`, `web3.py`, `ai.py`, `enterprise.py`, `staking.py`, `ausd.py`, `atomicswap.py`, `payments.py` | Deterministic OP_RETURN indexers; **not consensus** |
| Mining | `alpha/miner.py`, `stratum.py`, `pool.py`, `mine_alpha.py`, `pool_miner.py`, `stratum_miner.py` | CPU mining, getwork pool with pro-rata payouts, stratum v1 |
| Daemon/CLI | `alphad.py`, `alpha_cli.py` | Cookie auth, bootstrap download, pruning |
| Website | `alphaweb.py` + `website/` (15 HTML pages, JS, CSS, SVGs) | Static site + `/api/*` proxy to node RPC; rate-limited |
| Mobile | `mobile/` (Expo RN) | Wallet/stake/mine tabs; custom JS crypto; SecureStore/AsyncStorage |
| Tools | `tools/` (TG bot, price oracle, referral engine) | External scripts, env-config secrets |
| Tests | `tests/` (7 files) | Consensus basics, AES FIPS vector, staking, stratum auth, tokens |
| Deploy | `deploy_vps.sh`, `aws_deploy.sh`, `deploy_restart.sh`, `.github/workflows/release.yml` | PyInstaller binaries, optional Azure code signing |

### Working-tree hygiene notes

- Repo was **not under version control** before this audit; git was initialized and a baseline commit created.
- `.gitignore` correctly excludes `data-*/`, `mobile/node_modules/`, `wallet.json`, `.cookie`, `*.pem`, `.env`, `_vps.py`, `_scan*.py`, `_scan*.b64`, `community_*.json`, `.tmp_wallets/`.
- **Plaintext secrets exist on disk (untracked):** `_vps.py` contains a hardcoded SSH password for the production VPS; `community_main.json` contains **5 member WIF private keys** plus a 3-of-5 multisig redeem script; `_scan.b64` is a base64 copy of an AUSD scan script. These must be rotated/removed — see SECURITY_RISK_REPORT.md.
- `website/bip39.js` is a 0-byte file (empty) — verify whether `wallet.html` depends on it.

---

## 2. Consensus layer assessment

### Strengths
- Faithful Bitcoin port: 80-byte headers, BIP34, BIP65 CLTV, BIP66/112/147, SegWit v0, Taproot (BIP341/342 partial), NULLDUMMY, strict DER, low-S, witness commitments, median-time-past, retarget clamping, coinbase maturity, chainwork selection, checkpoints.
- Deterministic integer arithmetic throughout consensus; no floats in `blockchain.py`/`block.py`/`transaction.py` (floats appear only in RPC/policy/UI layers — acceptable but should be audited case-by-case).
- `MAX_MONEY` per-output and per-transaction checks exist in `check_transaction`.

### Confirmed defects (details in KEEP_MODIFY_REMOVE.md)

1. **Reorg UTXO corruption (HIGH).** `_connect_block`/`_disconnect_block` mishandle outputs spent *within the same block*: `applied_spent` restoration can resurrect spent outputs or lose created ones after a reorg → phantom UTXOs → potential inflation/double-spend. Needs a dedicated reorg test + fix before any PoS work.
2. **PSBT `prevout.n` AttributeError (MEDIUM).** `psbt.py` references a nonexistent field on the non-witness UTXO path → that path always raises.
3. **Schnorr script-path verification gaps (MEDIUM).** `verify_script_path` does not enforce BIP341 leaf version (`0xc0`) or BIP342 tapscript resource limits; accepts non-standard leaf encodings.
4. **Miner extranonce growth (MEDIUM).** `mine_block` appends a new push to the coinbase scriptSig per grinding cycle → unbounded growth → blocks become invalid once scriptSig exceeds limits.
5. **MTP semantics deviation (LOW-MED).** `_connect_block` passes current-block-inclusive MTP where Bitcoin uses the parent's MTP for finality/CSV checks.
6. **Missing tx-level sanity limits (LOW-MED).** No explicit per-tx vin/vout count caps or total-script-size checks at consensus level (weight bound partially covers this).
7. **No total-supply invariant check.** Supply is implicitly bounded by the subsidy schedule only; there is no per-connect assertion that UTXO sum ≤ MAX_MONEY. A belt-and-suspenders check is required for the "exactly 21M" guarantee.
8. **`assumeutxo`-style snapshot load trusts a base hash without proof** (`load_utxo_snapshot`) — must not be reachable without validation.

### Economics vs. spec
- Current: 50 ALPHA initial subsidy, 210k halving, Bitcoin genesis text/time, `pow_limit_bits = 0x1D00FFFF`, retarget 2016 blocks / 14 days, 10-min target, 4M weight, 100-block maturity.
- Requested testnet proposal (10 ALPHA, 120 s, 1,051,200 halving, 720-block retarget, 95/5 miner/validator split, 80/20 fee split) is **unimplemented** and must be simulated before mainnet.

---

## 3. Security findings (summary — full detail in SECURITY_RISK_REPORT.md)

| # | Severity | Finding |
|---|---|---|
| S1 | **CRITICAL** | Plaintext secrets in working tree: `_vps.py` SSH password; `community_main.json` five WIF keys + reserve redeem script. Rotate immediately; keep out of any repo/history. |
| S2 | **HIGH** | Wallet stores `hd_seed` (full HD seed) and per-key WIF **in plaintext** in `wallet.json` when unencrypted — the default state. Seed-at-rest protection is the weakest link. |
| S3 | **HIGH** | Custom cryptography everywhere: secp256k1, ECDSA, RFC6979, Schnorr, AES-256, RIPEMD-160, base58/bech32 — all hand-rolled in Python **and duplicated in JavaScript** (`website/wallet.html`, `mobile/src/alphacrypto.js`). Violates the "use established libraries" requirement and is unaudited. |
| S4 | **HIGH** | P2P: no peer banning/scoring; `_msg_headers` triggers `getdata` for headers **without validating PoW/continuity** → eclipse/bandwidth-amplification vector; no self-connection nonce check; UDP LAN discovery accepts unauthenticated beacons. |
| S5 | **HIGH** | `submitwork` (RPC pool) has **no rate limit** and performs a Python SHA-256d per submitted nonce → trivial CPU DoS of the node for anyone holding the cookie; alphaweb caps batch at 500 but RPC itself is unbounded. |
| S6 | **MEDIUM** | RPC dispatch is `getattr`-by-name: every public method (incl. `dumpprivkey`, `generatetoaddress`, `stakedistribute`, `ausdsetprice`) is reachable with only cookie auth; cookie file is the single factor. `generatetoaddress` on mainnet allows unlimited synchronous PoW grinding → node CPU DoS. |
| S7 | **MEDIUM** | `alphaweb` static file serving + `/api/*` proxy is reasonably rate-limited, but `X-Forwarded-For` is trusted unconditionally → rate-limit bypass via header spoofing when not behind a sanitizing proxy. |
| S8 | **MEDIUM** | AUSD is an **operator-custodied stablecoin** with admin-set price feed — contradicts "stablecoin issuance postponed"; mint heuristic (`_sender_addr` largest-output guess) can misattribute during catch-up. Recommend gating/removing before launch. |
| S9 | **MEDIUM** | Meta-protocol actor model: `sender` = first input's prevout script. A co-signed tx can attribute token/asset actions to an input owner who didn't intend the payload. Several `unapply`/rollback paths are buggy (notably web3 NFT order restore) → indexer state diverges after reorgs. |
| S10 | **MEDIUM** | Web wallet (`website/wallet.html`, ~1,400 lines) and mobile app perform key handling and tx signing with **custom in-browser/JS crypto**; WIF/seed stored in browser storage / AsyncStorage fallback (unencrypted if SecureStore unavailable). |
| S11 | **LOW-MED** | `getrawtransaction`, `listreceivedbyaddress`, `listtransactions`, `scantxoutset` are O(chain)/O(UTXO) per call — DoS surface on the RPC (localhost-only mitigates). |
| S12 | **LOW** | `estimatesmartfee` defined twice in `rpc.py` (second wins); `getblocktemplate` lacks longpoll/`capabilities: workid`; HTTP has no TLS (localhost model); JSON body size unbounded; error strings leak internals. |
| S13 | **LOW** | `miner.py`/`pool.py` share accounting is hash-verified (good) but stratum has no vardiff/payout persistence; pool credits live in memory only (restart loses pending payouts). |

---

## 4. Feature classification overview

See `EXISTING_FEATURES.md` for the complete inventory and `KEEP_MODIFY_REMOVE.md` for per-item verdicts. Headline calls:

- **KEEP (as-is or near):** UTXO/block/tx/script validation core, P2P framing + headers-first + compact blocks, wallet encryption plumbing, cookie-auth RPC pattern, alphaweb rate limiting, test suite skeleton, GitHub release workflow.
- **IMPROVE:** mempool (ancestor packages, feerate), wallet (seed-at-rest, KDF, BIP39), RPC (method scoping, rate limits, indexing), mining (getwork/stratum hardening), website (full redesign anyway), mobile (key storage).
- **REFACTOR:** meta-protocol actor attribution + rollback journaling; consensus-vs-policy separation; emission schedule for new params; indexer → pluggable "app layer".
- **REMOVE/FUTURE:** AUSD live issuance (postpone per spec), referral engine payouts (centralized hot wallet), community reserve keys handling, plaintext-scratch scripts.
- **FUTURE:** PoS finality layer (does not exist), EVM evaluation, bridges, Trust Wallet integration, stablecoin.

---

## 5. What does NOT exist yet (gap list vs. target)

1. PoS validator layer: registration, staking, deterministic set selection, votes, finality, slashing, unbonding — **none of it exists**. `alpha/staking.py` is a CLTV time-lock "yield" indexer and says so itself.
2. Hybrid fork-choice/finality relationship — undefined.
3. New emission schedule (10 ALPHA / 120 s / halvings / retarget) — constants are Bitcoin's.
4. Supply-cap consensus assertion; reward-allocation split (95/5, 80/20) — absent.
5. Established crypto libraries — everything is custom.
6. BIP39 wordlist/mnemonic flow in node wallet (helpers exist; no wordlist in repo; `bip39.js` empty).
7. Admin dashboard, monitoring, backup/restore tooling, security disclosure process — absent.
8. New brand identity, 3D logos, redesigned website — pending (see BRAND/WEBSITE plans).
9. External security audit — none has occurred; nothing in the repo claims one (good).

---

## 6. Recommended immediate actions (pre-implementation)

1. **Rotate compromised secrets** (VPS SSH password, community member keys if those wallets ever held value) and purge `_vps.py`, `community_main.json`, `_scan*` from disk; they are git-ignored but still exposed.
2. Approve the KEEP/MODIFY/REMOVE list and target architecture.
3. Then Phase 2+: threat models → consensus fixes (reorg bug first) → emission schedule simulation → PoS design → wallet hardening → brand/website.

**No destructive changes have been made. Awaiting your approval to proceed.**
