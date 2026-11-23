# KEEP / MODIFY / REMOVE / REFACTOR / FUTURE — Decision List

For every REMOVE/REFACTOR item: reason, affected files, dependencies, migration.
Ordered by priority. Nothing here has been executed — awaiting approval.

---

## REMOVE (or quarantine) — with justification

### R-1. AUSD stablecoin — **REMOVE completely** (user decision, Phase 2)
- **Why:** Operator-custodied fractional-reserve token with admin-set price oracle (`ausdsetprice`). Directly contradicts "stablecoin issuance is postponed." Mint heuristic can misattribute sender during index catch-up (`_sender_addr` largest-output guess). Creates a centralized liability and a misleading "USD" claim. **User approved full removal, not gating.**
- **Files:** `alpha/ausd.py` (delete), AUSD sections of `alpha/rpc.py` (`ausdinfo`, `ausdsetprice`, `ausdmintquote`, `ausdsync`, `mintausd`, `redeemausd`, related `_op`/helpers), `alpha/node.py` (`self.ausd` wiring + `ausd` attribute), `website/ausd.html` + nav/sitemap/app.js references, `tools/price_oracle.py`, `_scan_ausd.py`, `_scan.b64`, `alphaweb.py` `/api/ausd` route, tests touching ausd, `docs/USECASES.md` mentions.
- **Dependencies:** `node.py` instantiates `AUSD(...)`; `rpc.py` calls `self.node.ausd.*`; `alphaweb.py` proxies `ausdinfo`; website links page.
- **Migration:** Delete module + all call sites; keep git history for reference. Any on-chain AUSD meta-protocol state already indexed simply stops being served (indexer data is non-consensus; no chain migration needed). Add a `features` flag system anyway for future gated products.

### R-2. Referral payout engine — **REMOVE from launch scope**
- **Why:** Pays real ALPHA from a hot wallet via RPC on a schedule — centralized treasury liability, sybil-able (referral farming), no on-chain enforcement. Not part of protocol.
- **Files:** `tools/referral_engine.py`, `tools/alpha_tg_bot.py` (referral commands), `website/referral.html`, related `rpc.py`? (check `referral*` methods — none seen in RPC; bot-only).
- **Dependencies:** Telegram bot DB, `HOT_WALLET_WIF` env, node RPC.
- **Migration:** Disable cron; keep code archived. If community growth is needed, do it via documented treasury multisig process off-protocol.

### R-3. Plaintext secret scratch files — **REMOVE from disk (already git-ignored)**
- **Why:** `_vps.py` contains a live SSH password; `community_main.json` contains five WIF private keys + reserve redeem script. Even untracked, they are a breach waiting to happen (backups, sync, accidental `git add -f`).
- **Files:** `_vps.py`, `_scan_ausd.py`, `_scan.b64`, `community_main.json`, `.tmp_wallets/` (inspect then delete), `alpha_referrals.db` if present.
- **Dependencies:** None (scratch/ops artifacts).
- **Migration:** **Rotate** VPS SSH credentials and any community keys that ever controlled funds. Store secrets in a password manager / secrets manager, never in repo dir. Move `_scan*` logic into `tools/` only if still needed, without secrets.

### R-4. Old website theme/logo — **REMOVE (mandated redesign)**
- **Why:** User requirement: completely new brand, no reuse of theme/layout/logo.
- **Files:** `website/style.css`, `website/logo.svg`, `website/coin.svg`, per-page inline `<style>` blocks, `theme-color` meta (#f7931a Bitcoin orange).
- **Dependencies:** All `website/*.html` reference `style.css`, `app.js`, `coin.svg`/`logo.svg`.
- **Migration:** Rebuild `website/` against new design system (see BRAND_IDENTITY_PLAN.md / WEBSITE_REDESIGN_PLAN.md). Keep page *content* and `/api/*` endpoints; replace markup/CSS/assets wholesale.

### R-5. Dead/duplicate code bits
- `website/bip39.js` — **0 bytes**; remove or populate (see M-wallet: BIP39 needed).
- `rpc.py` duplicate `estimatesmartfee` (line ~2155 dead def) — remove first definition.
- `website/t.js` — verify usage; likely dead.
- `mobile/node_modules/` present locally — keep ignored; never commit.
- **Migration:** trivial.

---

## MODIFY (improve in place)

### M-1. Consensus fixes (do first — before ANY PoS work)
- `alpha/blockchain.py`: fix intra-block-spend undo (track per-tx created/spent separately; on disconnect restore in reverse order, re-add outputs created by disconnected txs **and** re-remove outputs spent by it — including spends of outputs created earlier in the same block).
- Add chain-level supply invariant: on every `add_block`, assert `total_supply() ≤ MAX_MONEY` (cheap: track running supply in BlockIndex/chain state).
- `alpha/miner.py`: bound extranonce grinding — reserve fixed scriptSig space or rebuild coinbase cleanly per attempt; enforce 100-byte scriptSig limit.
- `alpha/schnorr.py`: enforce BIP341 leaf version `0xc0` and BIP342 resource limits in `verify_script_path`.
- `alpha/psbt.py`: fix `prevout.n` → correct vout field.
- `alpha/blockchain.py`: use parent MTP (exclude current block) for CLTV/CSV/finality checks where Bitcoin does.
- Add per-tx sanity caps (max vin/vout counts, max scriptSig+scriptPubKey bytes) mirroring Bitcoin policy→consensus where applicable.
- **Tests:** new `tests/test_reorg.py` (intra-block spend reorg), `tests/test_supply.py`, extend vector tests.

### M-2. Emission schedule & network params
- `alpha/constants.py` + `blockchain.py::get_subsidy`/`subsidy`: implement configurable schedule. Proposed testnet: 10 ALPHA subsidy, 120 s target, 1,051,200-block halving, 720-block retarget, 95/5 miner/validator + 80/20 fee split — **as a proposal to simulate**, not yet consensus.
- Replace Bitcoin genesis message/time/nonce with Alpha-specific values per network.
- Extend/replace mainnet checkpoints for the new parameter set (current checkpoints assume Bitcoin schedule).
- Enforce **exactly 21,000,000 ALPHA**: subsidy schedule must sum to cap; add consensus assertion that issued supply never exceeds cap; define tail-emission rule (last subsidy truncated to remaining supply).
- **Tests:** emission-schedule property tests (sum == 21M exactly), halving boundary tests, retarget tests for new interval.

### M-3. Wallet hardening
- `alpha/wallet.py`: stop storing `hd_seed`/WIF plaintext — store only encrypted blob; require encryption for seed-bearing wallets or offer "watch-only" mode.
- KDF: replace custom iterated-SHA512 with standard `scrypt`/`argon2` (via `cryptography`/`argon2-cffi`) or document deviation; add wallet-file MAC (HMAC) for tamper evidence.
- BIP39: add wordlist + mnemonic generation/restore (node wallet currently only imports existing mnemonics).
- HD: add change chain (m/.../1/i) for privacy; gap-limit handling.
- `create_transaction`/`list_unspent`: maintain owned-script→UTXO index instead of full-set scans (perf + DoS).
- Fee estimation: replace heuristic with mempool-based estimator (exists in `mempool.estimate_fee` — wire it in).
- PSBT: fix bug; add multisig finalize paths; test vectors.
- **Never** log keys/seed; add explicit "show tx details before sign" payload for UI layers.

### M-4. RPC & API hardening
- `alpha/rpc.py`: method ACL — separate "wallet-sensitive" methods (`dumpprivkey`, `encryptwallet`, `generatetoaddress`, `stakedistribute`, `ausd*`) behind a second credential or disable on shared nodes; keep cookie for node ops.
- Rate-limit `submitwork`, `getwork`, `generatetoaddress`, `scantxoutset`, `getrawtransaction`.
- Replace O(chain) lookups (`getrawtransaction`, `listreceivedbyaddress`, `listtransactions`) with txindex queries.
- Bound request body size; constant-time cookie compare; generic error messages externally.
- `alphaweb.py`: only trust `X-Forwarded-For` from configured proxy IPs; add cache headers/ETag for `/api/*`; sanitize all reflected params.
- Document TLS termination requirement for any non-localhost exposure (nginx/caddy in front).

### M-5. P2P hardening
- `alpha/node.py`: validate header PoW + continuity before `getdata`; add self-connection nonce check; peer scoring + banning (misbehavior → disconnect + temp ban); addr-bucket diversity (per /16, per ASN where possible); outbound-only seed policy; stall timeout eviction.
- `alpha/net.py`: enforce per-peer recv rate limits; cap `addr`/`inv` floods; protect `_msg_addr` auto-connect (only connect to diverse, handshake-verified peers).
- `alphad.py`: replace HTTP bootstrap with HTTPS + signature/hash verification, or remove bootstrap entirely once seeds are stable.

### M-6. Mempool
- `alpha/mempool.py`: ancestor/descendant package tracking, ancestor-feerate eviction, CPFP package acceptance, witness-size policy limits; remove float feerate from consensus-adjacent paths (keep float only for display).

### M-7. Meta-protocol layer (app layer)
- Standardize actor attribution: require the payload-bearing tx to prove control (e.g., sign over payload hash, or restrict to single-input-owner txs for value-moving ops).
- Fix all `unapply` rollback bugs (start with `web3.py` NFT orders, `escrow.py` `_spk_of` None case); add a **reorg-consistency test harness** that applies random reorgs and asserts indexer state == rebuilt-from-scratch state.
- Label oracle/AI data as "publisher claims" in all APIs/UI.
- Consider moving high-value products (payments, invoices) to verifiable on-chain scripts rather than indexer-trust where feasible.

### M-8. Mining
- Keep hash-verified share model (it's sound). Add: persistent share/payout DB (survive restart), per-IP/session limits on stratum, vardiff, share-diff display, block-template version rolling, BIP310-ish sigop/witness commitment correctness check vs Bitcoin Core vectors.
- `getblocktemplate`: add `capabilities: ["proposal","workid","coinbasevalue"]`, longpoll option, correct `mutable`/`rules` fields.
- Ensure `submitblock` path can't be used to bypass mempool policy for free relay (standardness checks exist — verify).

### M-9. Mobile app
- Replace `alphacrypto.js` custom secp256k1/SHA-256/RIPEMD160 with `@noble/curves` + `@noble/hashes` (audited, pure JS, no native deps).
- Add BIP39 seed creation/restore UI; tx-review screen (network, to, amount, fee); require biometric/device auth for signing (`expo-local-authentication`); never store seed in AsyncStorage fallback — fail closed or warn loudly.
- Pin `mobile/package.json` deps; run `npm audit` in CI.

### M-10. Tests
- Add: reorg/meta-protocol consistency suite, Bitcoin Core `script_tests.json`/`tx_valid.json` vector runners, BIP32/BIP39/BIP143/BIP341 vectors, emission-schedule property tests, mempool policy tests, RPC auth/rate-limit tests, P2P malformed-message fuzz (small corpus), wallet encryption KATs.

---

## REFACTOR

### RF-1. Layer separation
- Enforce: `alpha/consensus/` (deterministic, no I/O, integer-only) vs `alpha/net`, `alpha/rpc`, `alpha/indexers`, `website`, `mobile`. Meta-protocols become a plugin registry loaded by `node.py` — each with `apply(tx, ctx)` / `revert(tx, ctx)` and a schema version, so rollback bugs are isolated and testable.
- Introduce a `features` flag set per network (mainnet/testnet/regtest) gating AUSD, referral, faucet, etc.

### RF-2. Crypto backend abstraction
- `alpha/crypto_backend.py` interface: `sign`, `verify`, `schnorr_sign/verify`, `aes_encrypt/decrypt`, `kdf`. Default impl → audited libs (`coincurve` or `secp256k1`, `cryptography`, `argon2-cffi`); keep pure-Python impl behind `ALPHA_PURE_PY=1` for reference/regtest only, never for mainnet key ops. Same for JS: `@noble/*` everywhere.

### RF-3. State/index architecture
- txindex: add spend-side indexing at connect time (record prevout spends too) → fixes historical "outgoing tx missing" gap.
- All indexers: single SQLite schema-versioned DB per product with WAL, prepared statements, and a `rebuild` command; journals for undo must be transactional (BEGIN/COMMIT per block).

### RF-4. PoS finality layer (NEW — does not exist)
- See TARGET_ARCHITECTURE.md §L2. New modules: `alpha/pos/` (validator set, votes, finality, slashing evidence), checkpoint fork-choice interaction, unbonding queue. This is the largest new build.

---

## FUTURE (explicitly deferred)

- **F-1.** PoS validator network (registration, staking, voting, finality, slashing) — Phase 6.
- **F-2.** High-performance execution layer (parallel sig verify, conflict detection) — Phase 8; evaluate after profiling; EVM only with full state-commitment design.
- **F-3.** Trust Wallet / third-party wallet integration — spec vectors + docs first, claim support only after provider acceptance.
- **F-4.** Stablecoin (post-AUSD redesign, if ever) — postponed per spec.
- **F-5.** Bridges — postponed; "prepare interfaces" only.
- **F-6.** Admin dashboard, monitoring stack, backup/DR runbooks — Phase 13/14.
- **F-7.** Market-data/CoinGecko-CMC readiness — only with real DEX volume.
- **F-8.** BIP324 encrypted transport (v2 P2P) — evaluate after base hardening.

---

## Dependency-ordered execution plan (summary)

1. Secrets rotation + scratch-file purge (immediate, non-code).
2. M-1 consensus fixes + tests (unblocks everything).
3. M-2 emission schedule simulation → approve params.
4. M-3/M-4/M-5/M-6 wallet, RPC, P2P, mempool hardening.
5. RF-1/RF-2 layering + crypto backend.
6. M-7 indexer fixes + reorg harness.
7. RF-4 PoS design → implement → adversarial tests.
8. M-8 mining polish; M-9 mobile; M-10 test expansion.
9. Brand + website (parallel track, no consensus deps).
10. Testnet launch → audit → mainnet checklist.
