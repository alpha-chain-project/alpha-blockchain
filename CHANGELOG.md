# Changelog

All notable changes to Alpha Blockchain are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
**No mainnet release until Phase 15 passes.**

## [Unreleased]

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

### Breaking changes
- **MAINNET/TESTNET economics changed** (50 ALPHA/10 min/210k halvings ->
  10 ALPHA/120 s/1,051,200 halvings, hard 21M cap). Genesis block hash
  changes; existing chain data and checkpoints are invalid. Nodes must
  be redeployed with fresh data dirs before the new schedule is used.
