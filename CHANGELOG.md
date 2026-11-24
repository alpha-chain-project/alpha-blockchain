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
