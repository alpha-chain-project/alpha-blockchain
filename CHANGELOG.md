# Changelog

All notable changes to Alpha Blockchain are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
**No mainnet release until Phase 15 passes.**

## [Unreleased]

### Universal Node Agent + device monitoring
- `agent/` — desktop control panel (tkinter) managing Node / Miner /
  Validator / Web independently: per-module start/stop/restart, Start All /
  Stop All, live metrics, real logs. Two modes: `remote` (systemd-over-SSH
  for the VPS) and `local` (spawn `alphad.py`, `stratum_miner.py`, validator,
  `alphaweb.py` as local processes with auto-restart).
- `agent_api.py` — token-authenticated HTTP API on `:8787` exposing live
  module status and control to paired devices; bearer token generated per
  install, stored in `config.json`.
- `mobile/` — new **Devices** tab in the Android app: pair an agent by
  URL + token, live status for all modules, per-module start/stop.
  Version bumped to 1.2.0 (versionCode 9). Old APK untouched until the new
  build is tested.
- `docs/audit/` — nine-document read-only mainnet audit (project,
  architecture, consensus, mining, wallet, API, infrastructure, roadmap,
  risk register).
- `website/downloads.html` — Node Agent card added; README updated.

### Mainnet validator pool, height-gated
- `MAINNET.validator_pool_spk` is the P2PKH for
  `1MhJ4VsCgwtQ41VCwZmhNt4pDwiHU65agf`. The spend key stays in
  gitignored `mainnet_pool.key`.
- `pos_pool_activation_height = 210240`. `pool_share` returns 0 before
  that height, so existing coinbases stay valid. From 210240 the
  coinbase must pay 5% of subsidy and 20% of fees to the pool.
- Miner and consensus both pass the block height into `pool_share`.
- Upgrade the miner and both seeds before height 210240.

### Mainnet genesis launch
- Testnet services stopped/disabled (data preserved at
  `alpha-testnet-data`, restartable anytime).
- `alpha-mainnet.service` — `--chain main` from genesis, P2P `:8333`
  (UFW open), RPC `127.0.0.1:8332`, stratum `:8335` (UFW open). No miner
  running — mining starts when the founder payout address is provided.
- `alphaweb-v2.service` repointed to mainnet RPC; whole site now reports
  `chain=main` (testnet banner auto-hides).
- Website content flipped to mainnet-live across all pages; faucet card
  auto-hides on mainnet (free-coin claims are testnet-only by consensus).
- `pos_require_pq=True` on MAINNET — classical attestations rejected.

### PQ-mandatory validators + wallet PQ persistence fixes
- `ChainParams.pos_require_pq` — TESTNET and MAINNET set `True`:
  classical (ECDSA-only) attestations are rejected in `add_vote`;
  validators MUST bind an ML-DSA key via OP_REGISTER_PQ and vote with
  hybrid signatures. REGTEST/PRIVATE unchanged (test flexibility).
- New RPC `posregisterpq` — generates an ML-DSA keypair in the wallet
  and broadcasts the OP_REGISTER_PQ binding tx (previously the payload
  existed but had no wallet/RPC path to chain).
- `posvote` RPC auto-builds hybrid PQ votes when `pos_require_pq` is
  set and the PQ secret is in the wallet; clear errors otherwise.
- Wallet bug fixes: `new_pq_address` on an encrypted+unlocked wallet
  silently dropped the key (appended to `pq_keys`, which `save()` never
  serializes for encrypted wallets) — new `_store_pq` routes through
  `encrypted_pq`/`_unlocked_pq` correctly; `walletlock` now also purges
  `_unlocked_pq` (PQ secrets stayed in memory after lock).
- New `Wallet.new_pq_key()` for bare ML-DSA keypairs (validator use).

### Public testnet relaunch on the PQ codebase
- VPS: old private/founder chain services stopped and disabled; datadir
  archived to `alpha-v2-data-main.founder-archived-*` (not deleted).
- New `alpha-testnet.service` — `--chain test` from genesis, P2P `:18333`,
  RPC `127.0.0.1:18332`, stratum `:18335` (UFW opened for 18333/18335).
- `alpha-testnet-miner.service` — 2-thread stratum miner paying
  `alphat1qr0cmae4ts0p5j95lnfk3n76aqgtt3n6ksrehwy`.
- `alphaweb-v2.service` repointed to the testnet RPC; site served on
  `http://68.178.163.58:8090` (IP only — domain stays disconnected).
- Deps installed on VPS: `pqcrypto 1.0.0` (ML-DSA verified), `argon2-cffi`.
- Website content refreshed: PQ security pages, vs-Bitcoin/Ethereum table,
  PoW-v2 mining docs, testnet ports, roadmap phase 15 (PQ) marked done.
- Browser wallet: passphrase envelope upgraded SHA-256 → PBKDF2-SHA-256
  (310k iter + salt), backward-compatible with legacy ciphertext.
- Wallet UI redesign: "New here? / Already have a wallet?" setup flow,
  security-state badge (encrypted vs unencrypted), feature badges.
- Wallet fixes: `wifDecode` now accepts all network WIF prefixes
  (0x80/0xEF/0x9E — testnet WIF import was broken); `checkMintParams`
  selector crash fixed; insecure-context warning on plain-HTTP opens.
- HTTPS enabled via `https://68.178.163.58.sslip.io` (Let's Encrypt,
  nginx → :8090) — required for WebCrypto (`crypto.subtle`) and camera
  QR scanning, both secure-context-only APIs. Plain
  `http://68.178.163.58:8090` still serves the site but the wallet
  shows an HTTPS warning there.

### Post-quantum security upgrade (Phases 1–6)
- **Phase 1 — `alpha/pqc.py`:** ML-DSA (FIPS 204, Dilithium) primitives
  via `pqcrypto`/liboqs — keygen/sign/verify for ML-DSA-44/65/87 plus
  SLH-DSA hash-based signatures for high-value vaults. Algorithm IDs are
  versioned (`ALG_*`) so future PQ schemes slot in via soft upgrade.
- **Phase 2 — hybrid signatures:** `pqc.hybrid_sign/hybrid_verify`
  produce `secp256k1-ECDSA(64B r||s) || ML-DSA-65(3309B)` — BOTH halves
  must verify, so an attacker must break ECC *and* lattices
  simultaneously. New witness program type `alphart1...` / `script_p2pq`
  spends; `count_witness_sigops` updated for PQ sigops.
- **Phase 3 — wallet hardening:** seed KDF upgraded to Argon2id
  (`argon2-cffi` added to requirements); wallet stores `pqkeys` —
  per-address ML-DSA keypairs encrypted under the same master key.
  New RPC surface: `new_pq_address`, `pq_addresses`, PQ spend creation.
- **Phase 4 — validator PQ attestation:** `OP_REGISTER_PQ` OP_RETURN
  binds an ML-DSA pubkey to a registered validator (journaled `regpq`
  undo + pos.json persistence). `PQ_VOTE_MARKER` votes carry hybrid
  secp256k1+ML-DSA-65 signatures over a domain-separated digest;
  `add_vote` enforces the PQ binding before accepting. Committed votes
  inside blocks get the same `cvote`/`cfinal` journal treatment.
- **Phase 5 — PoW quantum margin:** `block.pow_digest()` — blocks with
  `version >= POW_V2_MIN_VERSION (0x40000000)` use
  `SHA3-256(SHA256d(header))` as the work hash, so a single-hash
  cryptanalytic break no longer suffices. `BLOCK_VERSION` is now
  `0x60000000`; miner, stratum share checks, `getwork`/`submitwork`,
  and `check_pow` all route through `pow_digest` (version-gated, so all
  historical blocks still validate). `pow_v2_height` param makes v2
  mandatory past a height: MAINNET/TESTNET from block 1, PRIVATE at
  10000 (~4 days headroom from deployment at tip ~8650), REGTEST off.
- **Phase 6 — security audit pass:** verified existing defenses hold —
  RPC binds 127.0.0.1 with fail-closed cookie auth (constant-time
  compare) + `--no-sensitive-rpc` kill switch; P2P caps at 32 MB msgs,
  200 msg/s + 4 MB/s per peer, strike→ban, 10-out/32-in peer caps,
  orphan/addr/headers/compact-block assembly limits; mempool 50k-tx
  feerate eviction; stratum password auth + 300 s auth timeout +
  submit rate limits. Pool share credit requires a real PoW digest —
  fake hashrate cannot mint shares.

### Stratum miner stall fix + service hardening
- **`stratum_miner.py`:** workers now bump `extranonce2` and rebuild the
  header when a nonce sweep completes on an unchanged job — previously a
  static job (empty mempool, no new blocks) left miners re-grinding
  identical hashes forever, silently stalling block production.
- **`stratum_miner.py`:** `--threads N` children now get distinct
  `extranonce2` biases (`i * 2^32/N`) so parallel processes never grind
  duplicate `(coinbase, nonce)` pairs — roughly doubles effective
  hashrate vs. the old shared-GIL/duplicate-work behaviour.
- **`stratum_miner.py`:** after submitting a block solution the worker
  advances past that nonce instead of resubmitting it (was spamming
  `duplicate block` rejects until the next notify arrived).
- VPS `alpha-miner.service` (systemd --user) updated to run the fixed
  miner with `Restart=always` + unbuffered logs at
  `/home/alphabetin/miner.log`.

### Mainnet genesis — live, supply 0, mining awaits payout address
- `alpha-mainnet.service` deployed on VPS: P2P `68.178.163.58:8333`,
  stratum `:8335`, RPC `127.0.0.1:8332` (cookie auth, localhost only).
- Chain at genesis (height 0), `supply: 0.0` — PoW-only (`pos_enabled=False`),
  no miner configured until owner supplies payout address.
- PoW limit `0x1E0FFFFF` with 720-block retarget — difficulty adjusts to
  real hashrate automatically.

### Visual-diagram website pass + API security hardening
- **Inline SVG diagrams added sitewide** so every concept is visual:
  architecture layer stack (L0–L4) + finality flow, index "How Alpha
  works" stack, mining flow (job→grind→verify→payout + reject path),
  wallet key-security flow (seed→HD→AES-256-GCM→ciphertext),
  tokenomics cumulative-emission curve with 21M cap line, roadmap
  15-phase timeline (done/partial/pending colors + launch gate),
  security defense-in-depth concentric layers, DEX order settlement
  flow, validator lifecycle (bond→register→committee→attest→
  finalize→earn + slash path).
- **`alphaweb.py` rate-limit hardening:** catch-all 120 req/min/IP on
  every `/api/*` route without a specific rule — previously unlisted
  routes (block/, tx/, mempool…) proxied node RPCs unlimited =
  unauthenticated DoS amplification. `X-Forwarded-For` now trusted
  only from localhost peers (nginx), closing an IP-spoofing bypass.
- **`alpha/rpc.py`:** cookie auth compare switched to
  `hmac.compare_digest` (constant-time).
- **`pool_miner.py`:** fixed `--help` crash (bare `%` in argparse help).
- **Stale-page sync (second sweep):** architecture, technology, index,
  ecosystem, developers, downloads, security, tokenomics, whitepaper,
  coin, validators, dex, mining — all now reflect implemented state
  (PoS/DEX/payments/testnet/faucet live on testnet/regtest).
  Nav highlighting fixed for 8 "More" pages.
- 162/162 tests pass.

### Recruitment/onboarding — public faucet + validator guide + ecosystem roadmap
- **Public faucet (alphaweb):** `GET /api/faucet?address=…` sends a fixed
  10 ALPHA (testnet/regtest only — `claimfaucet` still rejects mainnet).
  Limits: 5 attempts/day/IP (`_RL_RULES`) + one claim per address per
  24 h, persisted to `<datadir>/faucet_state.json` (survives restarts,
  slot reserved before send, rolled back on failure). Verified live:
  claim → txid, second claim → "next claim in 23h 59m".
- **Wallet page:** faucet card (address input + claim button + status).
- **`validators.html` updated to v2 reality:** POSBOND bonds, committee,
  in-block POSV votes, delegation, OP_CLAIM rewards, OP_ROTATE; new
  "How to join (testnet)" 6-step onboarding; stale v1 limitations fixed.
- **`ECOSYSTEM_FUTURE.md`:** professional post-launch product roadmap —
  Tier 1 products on existing modules (governance, vesting, streaming,
  savings circles, prediction markets, merchant plugins, WhatsApp bot,
  multisig UI), Tier 2 engineering, Tier 3 strategic, go-to-market,
  explicit non-goals.

### Full-project audit pass (community links, secrets, stale docs, VPS hygiene)
- **Community links removed:** old-project Telegram/Discord/Reddit URLs
  stripped from `site.js` (nav dropdown + footer), `community.html`
  (now "coming soon" cards), `contact.html`, and index JSON-LD `sameAs`.
  New official channels will be added when created.
- **Wallet QR scanner vendored:** `html5-qrcode@2.3.8` now served locally
  (`assets/html5-qrcode.min.js`) instead of unpkg CDN — no third-party
  JS on the wallet page.
- **README rewritten:** was describing the old Bitcoin-clone (50 ALPHA /
  210k halvings / "mainnet live" / wrong GitHub org). Now documents the
  real protocol (10 ALPHA / 120 s / 1,051,200 halvings / 21M cap), PoS,
  mining options, layout, pre-launch status.
- **`deploy_vps.sh`:** repo URL fixed to `alpha-chain-project` org.
- **`community_setup.py` → `multisig_setup.py`:** the 25%-reserve /
  "Bitcoin schedule" tool is replaced by a generic N-of-M P2SH multisig
  generator (`--members`, `--required`) with NO allocation assumptions —
  user decision: no community share system.
- **VPS hygiene (live fixes):**
  - Old-project `alphaweb.service` (:8080) + `alpha-bot.service` stopped
    and disabled — they were still serving the previous project.
  - nginx `alpha-ip` vhost repointed `proxy_pass` 8080 → 8090, so
    `http://<vps>/` now serves the v2 site (was serving the old project).
  - `alphaweb-v2.service` + `alpha-reg2.service` created (systemd user,
    auto-restart + linger) — public explorer backend and regtest node
    now survive reboots; alphaweb bound to 127.0.0.1 (nginx-only path).
- Verified: 162/162 tests, all Python compiles, all JS parses, 23 website
  pages + sitemap consistent, no secrets in tracked files, live external
  site + API responding.

### Phase 10 cont. — txindex spend value + API security report
- `alpha/blockchain.py`: new `utxo_txout_lookup(block)` — resolves
  prevouts to full `TxOut` (value + script_pubkey), incl. intra-block
  outputs; `on_block_connected` hook now passes it as a 4th arg.
- `alpha/txindex.py`: spend-side (`direction=-1`) rows record the actual
  spent amount instead of 0; script-only lookups keep value=0 for
  back-compat (old blocks/backfill).
- `alpha/node.py`: hook lambda forwards `txout_lookup` to TxIndex.
- `tests/test_txindex.py`: 3 tests — spend value, script-lookup
  back-compat, reorg unapply. Suite: **162 tests**.
- `API_SECURITY_REPORT.md`: auth model, sensitive-method ACL, RPC +
  REST rate limits, mining/stratum abuse resistance, index layer,
  honest residual risks.

### Spec-gap closure release (security-first)
- **P2P eclipse/Sybil hardening (HIGH):** new `alpha/addrman.py` —
  /16 + group-diversity buckets, per-group caps, feeler connections,
  bucket scoring, public-IP filtering (incl. multicast/reserved).
  `alpha/node.py`: addr gossip no longer triggers outbound connects
  (addrpool-only), `addrman.select()` for outbound peers, feeler loop.
  `alpha/net.py`: inbound connection cap in `PeerServer`.
  `tests/test_addrman.py` (12 tests).
- **Pruned-node wiring:** `Blockchain(prune_keep=)` + post-load re-prune,
  honest `is_pruned`; RPC `pruneblockchain` (sensitive-gated);
  `getblock`/`getblockheader`/`getblockchaininfo` report pruned state.
- **BIP39 mnemonics:** `alpha/bip39.py` + `alpha/bip39_words.py`
  (official 2048-word list, checksum-verified, passphrase support);
  wallet `init_hd_mnemonic`, RPC `importmnemonic`/`dumpmnemonic`.
  `tests/test_bip39.py` uses official BIP39 vectors.
- **Market-data API:** `alpha/market.py` TradeLog + OHLCV engine;
  trades indexed from `dex.fill`/`amm.swap`; RPC
  `getmarketdata`/`getcandles`/`gettrades`; public alphaweb routes
  `/api/market`, `/api/candles`, `/api/trades` (rate-limited).
  `tests/test_market.py`.
- **Payments product:** invoice `payer` field + `paymenturi`;
  RPC `createinvoice`/`payinvoice`/`getinvoice`/`paymenturi`/
  `listinvoices`; public `/api/invoice/<id>` status route.
  `tests/test_payments.py`.
- **Node operator dashboard:** `getpeerinfo` extended (ban flag,
  connection duration), `getbanlist`, `/api/peers`, `/api/bans`,
  `/api/nodeinfo`; `website/dashboard.html` read-only status page.
- **Third-party wallet kit:** `docs/WALLET_INTEGRATION.md` +
  `docs/wallet_vectors.json` (24 key / 18 message / tx-sign vectors)
  generated by `tools/export_wallet_vectors.py`.
- **CPFP:** mempool `ancestors_of`/`package_entries`; block template
  now selects by ancestor package feerate with dependency-ordered
  inclusion (fixes latent child-before-parent ordering bug).
  `tests/test_cpfp.py`.
- **Security report consolidation:** `SECURITY_AUDIT_REPORT.md` master
  index mapping spec §15 report names to repository documents.
- **3D-style brand renders:** `brand/renders/` — OG image, social
  avatar, social banner SVG masters via `tools/render_brand.py`
  (PNG export on cairo-enabled CI).

### Phase 1 — Codebase audit (2026-11-22)
- Initialized git; baseline checkpoint `bc6df75`.
- Full repository audit completed; 12 reports created:
  `PROJECT_AUDIT.md`, `EXISTING_FEATURES.md`, `KEEP_MODIFY_REMOVE.md`,
  `TARGET_ARCHITECTURE.md`, `SECURITY_RISK_REPORT.md`,
  `MINING_SECURITY_REPORT.md`, `VALIDATOR_SECURITY_REPORT.md`,
  `WALLET_SECURITY_REPORT.md`, `WEBSITE_REDESIGN_PLAN.md`,
  `BRAND_IDENTITY_PLAN.md`, `DEVELOPMENT_ROADMAP.md`,
  `DATABASE_AND_MIGRATION_PLAN.md`.
- Key findings: plaintext secrets on disk (rotate!), reorg UTXO bug,
  no PoS layer exists, custom crypto stack, wallet plaintext seed default,
  P2P/RPC DoS gaps, AUSD custodial stablecoin.

### Phase 2 — Threat models & emission simulation (2026-11-22)
- `THREAT_MODELS.md` — per-component threat models (consensus, mining,
  validators, wallet, P2P, RPC, data, website, ops, ecosystem).
- `tools/emission_sim.py` + `EMISSION_SCHEDULE.md` — verified the proposed
  10 ALPHA / 1,051,200-halving schedule exceeds 21M by 24,000 ALPHA;
  tail-truncated era 9 (873,600 blocks) yields **exactly** 21,000,000 ALPHA
  with zero dust at height 10,334,400.
- User decisions recorded: **AUSD → remove completely**; **web wallet → keep,
  fully hardened**; emission → simulate proposed params.

### Phase 3 — Brand identity (2026-11-22)
- Original SVG brand system in `brand/`: chain logo (mark, horizontal,
  monochrome, favicon), ALPHA coin logo, design tokens (`tokens.css`),
  `BRAND_GUIDELINES.md`. No old-theme assets reused.

### Phase 4/7 — Consensus hardening + exact 21M emission (2026-11-22)
- `alpha/blockchain.py`:
  - **Reorg fix:** intra-block-created outputs are no longer recorded in
    the disconnect undo set — they are removed by the "remove outputs"
    pass. Previously they were resurrected as phantom UTXOs on reorg.
  - Coinbase UTXOs created/spent intra-block now carry correct height +
    median-time-past.
  - CLTV/CSV script context now uses the parent-chain MTP
    (`prev_mtp`), matching Bitcoin's `nLockTimeCutoff`.
  - `subsidy()` honors `params.last_issuance_height` (hard truncation).
  - Supply cap: cumulative issued subsidy tracked per connection and
    asserted `<= MAX_MONEY` (21,000,000 ALPHA) on every block connect;
    rolled back correctly on disconnect. Disabled (`None`) only for
    assumeutxo snapshot loads where issuance is unknowable.
- `alpha/constants.py`:
  - New `ALPHA_*` emission constants: 10 ALPHA subsidy, 120 s spacing,
    halving every 1,051,200 blocks, `last_issuance_height=10,334,400`,
    difficulty retarget every 720 blocks (24 h timespan).
  - MAINNET + TESTNET switched to the ALPHA schedule; REGTEST keeps
    fast Bitcoin-like params for testing.
  - MAINNET checkpoints cleared — the genesis block changed (10 ALPHA
    coinbase), so pre-tokenomics checkpoint hashes are stale and must be
    re-issued by operators.
- `alpha/miner.py`:
  - Coinbase subsidy now comes from `chain.subsidy(height)` so the
    truncated final era is honored.
  - `mine_block()` rewritten: serialized-header buffer with in-place
    nonce patching; on nonce-space exhaustion the 4-byte coinbase
    extranonce is incremented in place (was: appended a new push per
    cycle, overflowing the 100-byte scriptSig consensus limit).
    Falls back to nonce-only grinding when no extranonce space exists.
- `alpha/stratum.py`: job subsidy now uses `chain.subsidy()` (was a
  duplicated formula missing `last_issuance_height` truncation).
- `alpha/psbt.py`: fixed `OutPoint.n` -> `OutPoint.vout` (2 sites).
- `alpha/schnorr.py`: enforce BIP341 tapscript leaf version 0xc0.
- `tests/test_reorg.py` (new): intra-block spend disconnect, real
  side-branch reorg phantom-UTXO checks, subsidy truncation, supply
  accounting.
- `tests/test_consensus.py`: mainnet schedule tests updated to the ALPHA
  emission; added exact-21M total-issuance test.

### Phase 9/12 — AUSD removal + RPC fail-closed + website rebuild (2026-11-24)
- **AUSD removed completely** (user-approved): deleted `alpha/ausd.py`,
  `tools/price_oracle.py`; stripped AUSD wiring from `alpha/node.py`,
  `alpha/rpc.py`, `alphaweb.py` (`/api/ausd` route), `tools/alpha_tg_bot.py`.
- **RPC auth hardened:** `alpha/rpc.py` + `alpha/node.py` — requests without
  valid credentials are now denied (fail-closed) instead of served
  unauthenticated when auth is configured off/missing.
- **Website fully rebuilt** (`website/`): 21 new pages on the v2 brand —
  index, technology, architecture, coin, tokenomics, mining, validators,
  explorer, wallet, developers, api, whitepaper, roadmap, security,
  tokens, dex, ecosystem, downloads, news, about, community, contact —
  plus `robots.txt` + `sitemap.xml`. All old pages/assets deleted
  (`app.html`, `ausd.html`, `guide.html`, `stake.html`, `referral.html`,
  `mine.html`, `support.html`, old css/js/manifest/sw). Design system in
  `website/assets/site.css|site.js`; wallet logic in `wallet-core.js` +
  `wallet-scan.js`.
- `preview/index.html` — local project preview hub (brand, emission,
  roadmap, security status, live regtest stats).
- Tests: 56/56 pass.

### Phase 6 v1 — PoS validator finality layer (2026-11-24)
- New `alpha/pos.py`: OP_RETURN validator registry (`POS` payload),
  bond = open CLTV stake positions (real UTXO collateral), domain-separated
  ECDSA attestations (network magic + height + block hash), stake-weighted
  2/3 checkpoint quorum, equivocation slashing, journal/undo + `pos.json`
  persistence.
- `alpha/blockchain.py`: `finality_guard` hook — reorgs that would undo a
  finalized checkpoint are rejected.
- `alpha/constants.py`: `pos_enabled`, `pos_checkpoint_interval`,
  `pos_min_bond`, `pos_finality_window` per network. Regtest+testnet ON;
  **mainnet OFF** pending Phase 6b/audit.
- `alpha/node.py`: PosDB wired into block connect/disconnect hooks;
  `posvote` P2P message handler with flood relay.
- `alpha/rpc.py`: `posinfo`, `posvalidators`, `posvotes`, `posfinality`,
  `posevidence`, `posregister`, `posvote`.
- `tests/test_pos.py`: 10 tests — registration/bond, vote validation,
  quorum finality, reorg-guard reject/allow, equivocation slash.
- Honest scope: attestations gossiped (not yet in-block), no committee/
  delegation/reward-disbursement/confiscation — Phase 6b.
- Tests: 66/66 pass.

### Phase 6c/8 — committed votes, reward split, perf (2026-11-25)
- `alpha/pos.py` v2: POSV OP_RETURN payload commits attestations inside
  blocks (`encode_votes_payload`/`find_pos_votes`); `apply_block` runs
  full `add_vote` validation per committed vote and journals
  `cvote`/`cfinal` ops so reorgs void committed votes and any finality
  they created. Slash confiscation accounting (`confiscated_sats`,
  persisted, in `posinfo`/slash events) — on-chain seizure still Phase 6d.
- `alpha/constants.py`: `validator_pool_spk`, `pos_subsidy_share_bps`
  (500 = 5%), `pos_fee_share_bps` (2000 = 20%). All networks leave the
  pool spk unset → split OFF until ops defines the pool spend path.
- `alpha/miner.py`: coinbase emits `[miner_out, pool_out]` when the pool
  spk is configured.
- `alpha/blockchain.py`: consensus check — coinbase must pay ≥ the
  protocol share to `validator_pool_spk` ("coinbase missing validator
  pool share"); O(1) intra-block UTXO lookups via txid map (was O(n²));
  O(1) `total_supply()` via incremental `_supply` tracking (exact across
  reorgs; recomputes after assumeutxo snapshot).
- `alpha/aes.py`, `alpha/crypto.py`: cryptography-backed backends with
  pure-Python fallbacks (Phase 9 partial).
- `alpha/rpc.py`: sensitive-method ACL + `--no-sensitive-rpc`.
- `alpha/net.py`/`alpha/node.py`: P2P rate limits, peer violations,
  banning, getdata caps, self-connect rejection.
- `tests/test_adversarial.py`: 11 consensus attack tests; `test_pos.py`
  +9 (committed votes, reorg-void, reward split, confiscation);
  `test_pool.py` new. Wallet ResourceWarning fixed.
- Tests: 90/90 pass (1 skip).

### Phase 6d — bond seizure, committee, testnet pool (2026-11-25)
- `alpha/pos.py`: new **POSBOND** instrument — `posbond_spk(unlock)` is a
  bare-CLTV anyone-can-spend output; `encode_bond`/`find_pos_bond` wire
  format (op 0x02). Consensus bonds are now distinct from the non-
  consensus STK product (STK positions no longer count as validator bond).
- `alpha/blockchain.py`: **bond-seizure consensus rule** — a spend of a
  tracked POSBOND output may only pay the owner's p2pkh/p2wpkh, or
  `validator_pool_spk` when `posdb.is_slashed_pkh(owner)`. Mixed-owner
  bond spends rejected. CLTV still gates timing (seizure at unlock).
- `alpha/pos.py`: deterministic **committee sampling** —
  `pos_committee_size` N>0 restricts voting weight + quorum to the N
  validators with smallest sha256(pubkey‖parent-hash) per checkpoint.
  `pool_share()` is now the single source for miner + consensus math.
- `alpha/constants.py`: `pos_committee_size` param; **TESTNET**
  `validator_pool_spk` set (5%/20% split now consensus-live on testnet).
- `testnet_pool.key`: testnet pool WIF (gitignored via `*.key`).
- `alpha/node.py`: `chain.posdb` wired for the seizure rule.
- Tests: test_pos 26 (seizure ×6, committee, POSBOND migration);
  helpers now build exact-fee coinbases (`_mine_block_txs`) so pool
  fee-share stays correct with appended txs.
- `AUDIT_READINESS.md`: Phase 15 audit scope + known limitations.
- `OPS_RUNBOOK.md`: backup/restore drill verified (105 blocks, exact
  height/supply/UTXO match after reload).
- Tests: 97/97 pass (1 skip).

### Phase 6e + fuzz/load (2026-11-25)
- `alpha/pos.py`: **delegation** — POSBOND payload accepts optional
  33-byte delegate pubkey (op 0x02, len 62); weight follows delegate,
  unstake proceeds stay with funder; delegated bonds ARE seized when
  the delegate is slashed (`is_slashed_position`).
- `alpha/pos.py`: **reward accounting** — actual coinbase pool inflow
  tracked per height (`inflow_by_height`); at each finalized checkpoint
  the epoch inflow distributes pro-rata to attesting validators
  (`rewards`, `undistributed_sats`, journaled `rwd`/`rwdust`/`poolinf`,
  persisted in pos.json). Wallet distribution remains an ops process.
- `alpha/blockchain.py`: seizure check now uses full position records
  (delegate-aware).
- `tools/fuzz.py`: deterministic fuzz harness — 100k iters × 4
  surfaces (deserializers, script engine, PoS payloads, P2P framing)
  → clean.
- `tools/bench.py` + `PERFORMANCE_BENCHMARK_REPORT.md`: real numbers —
  ~2,820 blocks/s regtest connect, ~404 ECDSA verify/s (bottleneck,
  motivates parallel sig-verify), ~175k script evals/s.
- Tests: test_pos 31 (delegation ×3, rewards ×2). Full suite pending.

### Phase 8 cont. — signature verification perf (2026-11-24)
- `alpha/crypto.py`: SEC1 bytes passed directly to
  `EllipticCurvePublicKey.from_encoded_point` — pure-Python
  `parse_pubkey` bypassed on the audited path (~404 → ~697 verify/s).
- `alpha/blockchain.py`: `_connect_block` split into resolve →
  **parallel script verification** (`ThreadPoolExecutor`,
  `verify_workers` auto ≤4; errors re-raised in job order =
  deterministic) → sequential accounting. ~9% on 12-input signed
  blocks; remaining cost is the GIL-bound Python script engine.

### Phase 6f (partial) — on-chain reward claims (2026-11-24)
- `alpha/pos.py`: **OP_CLAIM (0x04)** payload — validator-signed claim
  binding pubkey + amount + claimant pkh (`CLAIM_DOMAIN` digest).
  `find_pos_claims`/`parse_claim`/`verify_claim`/`encode_claim`.
- `alpha/blockchain.py`: `_check_pos_claims` consensus rule — claim tx
  must spend a `validator_pool_spk` UTXO (pool-funded, never minted),
  signature valid, validator registered & un-slashed, cumulative
  per-block claims ≤ accrued rewards, tx pays ≥ amount to the signed
  claimant's p2pkh/p2wpkh.
- `PosDB`: journaled `claim` ops decrement `rewards`, credit
  `claimed_sats` (persisted + in `posinfo`/`status`); reorg restores.
- Honest limits documented: pool key still co-signs (P2PKH pool, no
  covenant script); instant seizure impossible under bare-CLTV bonds;
  key rotation + long-range recovery policy still open.
- Tests: test_pos 38 (+7 claim cases). Suite: **109/109**.

### Phase 6f (cont.) — key rotation + long-range policy (2026-11-24)
- `alpha/pos.py`: **OP_ROTATE (0x05)** — old key signs rotation to a
  fresh pubkey (`ROTATE_DOMAIN` digest). Journaled `rotate`/`rotdeleg`
  ops: old record → inactive + `rotated_to`; new record inherits the
  effective `bond_pkh` so self-bonded weight follows; accrued rewards
  move to the new key; delegated POSBOND positions re-delegate.
  Lenient like registration (bad sig/existing pubkey/slashed → ignored).
- `_bond_pkh()` effective-pkh lookups wired through weight, quorum,
  seizure (`is_slashed_pkh`), confiscation and validator listings.
- Long-range recovery policy SPECIFIED in `AUDIT_READINESS.md §LRP`:
  genesis sync is the only trustless path; snapshot/bootstrap sync is
  trusted-source and requires out-of-band finalized-checkpoint
  verification; pos.json is journaled state rebuilt by replay.
- Tests: test_pos 45 (+7 rotation). Suite: **116/116**.

### Phase 15 prep — audit readiness final pass (2026-11-24)
- `AUDIT_READINESS.md` updated to current state: OP_CLAIM/OP_ROTATE in
  scope, delegation+rotation no longer listed as missing, fuzzing and
  adversarial suites marked done, testnet deploy marked done, §LRP
  long-range policy, auditor quickstart added.
- `requirements.txt` created — pins `cryptography==50.0.2` (sole
  runtime dep; everything else stdlib).
- Repo verified clean: no secrets tracked (`_vps.py`,
  `community_main.json`, `*.key`, `.env` all gitignored).

### Ops — public testnet on VPS (2026-11-24)
- v2 codebase deployed to `alphabetin@68.178.163.58:~/alpha-v2`,
  testnet node on P2P `:20333` (public, ufw-open) + RPC `127.0.0.1:20332`
  (localhost, cookie auth); systemd user service, auto-restart + linger.
  Verified: genesis parity, `posinfo`, real cross-internet P2P
  handshake, re-connect after restart. See OPS_RUNBOOK.md.

### Phase 8 cont. — auditor engagement + mempool hardening (2026-11-25)
- `AUDITOR_BRIEF.md` — self-contained engagement package for an
  external security firm (scope, params, test evidence, known
  limitations, repro commands, deliverables).
- `alpha/mempool.py`: **capacity cap + eviction** — previously
  unbounded (memory-DoS vector). `max_entries=50_000`; on full,
  lowest-feerate residents evicted, newcomer must beat best safe
  victim's feerate; ancestors of the newcomer (and txs whose
  descendants intersect them) never evicted; `_remove` cascades.
  Policy-only — consensus untouched.
- `alpha/crypto.py`: `_cryptography_ecdsa_sign` — RFC6979 nonce still
  ours, `k*G` delegated to OpenSSL. Signatures **bit-identical** to
  pure-Python path; ~20 → ~886 signs/s (wallet/service signing).
- `tools/bench.py`: + `bench_mempool` (accept throughput, ~1,388
  signed txs/s measured). `PERFORMANCE_BENCHMARK_REPORT.md` updated.
- Tests: +2 mempool-cap cases. Suite: **118/118** (1 skip).

### Phase 8 cont. — package limits verified + remaining benchmarks (2026-11-25)
- Mempool ancestor/descendant limits (25/25, 101k WU package) were
  already implemented — now covered by tests
  (`test_ancestor_limit_rejects_26_deep_chain`,
  `test_descendant_limit_rejects_26th_child`).
- `tools/bench.py`: + `bench_sign` (ECDSA sign ~881/s),
  `bench_utxo_growth` (flat connect to utxo=2,000 — dict O(1)),
  `bench_p2p_messages` (inv codec ~25k msg/s).
  `PERFORMANCE_BENCHMARK_REPORT.md` updated — all Phase 8 bench items
  now measured or explicitly scoped out.
- Tests: +2 package-limit cases. Suite: **120/120** (1 skip).

### Phase 8 cont. — regtest difficulty fix + long-chain memory (2026-11-25)
- **Bug found via long-chain bench**: REGTEST retargeted every 2,016
  blocks; simulated blocks can't meet target spacing so difficulty
  ratcheted 4x harder per interval — ~15k-block chains became
  effectively unmineable.
- Fix: `pow_no_retargeting` ChainParams flag (Bitcoin regtest
  semantics) — REGTEST keeps `pow_limit_bits` forever; MAINNET/TESTNET
  retargeting unchanged. `test_retarget_math` moved to a
  retarget-enabled params clone; +`test_regtest_difficulty_never_retargets`.
- `tools/bench.py`: + `_rss_mb` (Win32 working set) +
  `bench_long_chain` — 20k coinbase-only blocks: RSS 30.6→59.5 MB
  (~1.9 KB/UTXO, linear); connect stays flat.
- Tests: +1 regtest-difficulty case. Suite: **121/121** (1 skip).

### Website — professional nav + SEO meta pass (2026-11-25)
- `site.js`/`site.css`: nav rebuilt — 7 primary links + "More"
  dropdown (15 secondary pages + socials), "Open Wallet" CTA, live
  netchip. Removed horizontal-scroll hack; fixed 68px bar, subtle
  hover lift, logo glow, active states inside dropdown, proper mobile
  menu (absolute panel, Escape/outside-close, aria-expanded).
- All 21 non-index pages: OG + Twitter card meta injected from
  title/description (og:type/title/description/image, twitter:card/
  title/description). Canonical/robots already present site-wide.
- Responsive: burger breakpoint 1024px, full-width dropdown panel,
  netchip hidden <420px, focus-visible outlines added.

### Live-test fixes — wallet sign/verify, posbond RPC, EC fast path (2026-11-25)
- Found via live regtest RPC testing:
  - `verifymessage` was P2PKH-only → every bech32 sign→verify failed.
    Now accepts P2PKH + P2WPKH destinations (+ regression test).
  - `point_mul(k*G)` ran pure-Python ~50ms/op — wallet `addresses()`
    took **45.7s** for 149 keys (all wallet RPCs appeared hung).
    `_openssl_mul_g` fast path (SEC1 decode is one modular sqrt):
    addresses() **45.7s → 1.46s**, keygen ~20 → ~482/s, suite 49s → 28s.
  - New `posbond` RPC — bond ALPHA as slashable POSBOND position
    (unlock height, optional delegate, auto-register). Previously
    bonding was impossible via RPC/wallet.
- Live-verified on node: sendtoaddress roundtrip, sign/verify message,
  posbond → register → posvote → **finality at height 330**.
- Tests: +1 signmessage roundtrip. Suite: **122/122**.

### Breaking changes
- **MAINNET/TESTNET economics changed** (50 ALPHA/10 min/210k halvings ->
  10 ALPHA/120 s/1,051,200 halvings, hard 21M cap). Genesis block hash
  changes; existing chain data and checkpoints are invalid. Nodes must
  be redeployed with fresh data dirs before the new schedule is used.
