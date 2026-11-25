# Development Roadmap — Alpha Blockchain

Phases per spec §16, mapped to concrete work items from the audit. Each phase
ends with the required report (files created/modified/removed, features,
tests+results, security findings, remaining vulns, website/responsive results,
next steps) and a `CHANGELOG.md` entry. **No mainnet until Phase 15 passes.**

---

## Phase 1 — Existing codebase audit ✅ (this deliverable)
- [x] Full repo inspection
- [x] 12 audit/planning docs created
- [x] Git baseline checkpoint (`bc6df75`)
- [ ] **Awaiting approval** before Phase 2 implementation

## Phase 2 — Threat models & architecture spec — ✅ Done
- Component threat models: consensus, mining, validators, wallet, P2P, RPC,
  DB, website, deployment, supply-chain → `THREAT_MODEL_*.md`
- Finalize TARGET_ARCHITECTURE decisions (PoS state location, bond script,
  vote transport, reward distribution, parameters)
- Emission-schedule simulation for proposed params (prove ≤21M exactly)
- Security disclosure process doc (`SECURITY.md`)

## Phase 3 — Brand identity & logos — ✅ Done
- `brand/` masters: chain logo (3D+SVG+variants+favicon), coin logo set
- `BRAND_GUIDELINES.md`, design tokens, component previews

## Phase 4 — Core PoW improvements — 🟡 Partial
- Fix reorg/UTXO bug (M-1) + reorg tests
- Emission schedule implementation + supply-cap assertion + genesis/checkpoint regen
- Parent-MTP fix, Schnorr leaf/version fixes, PSBT fix, extranonce fix
- Mempool ancestor packages + policy limits (M-6)
- Bitcoin Core vector test runners (script/tx/BIP32/BIP39/BIP143/BIP341)

## Phase 5 — Mining security & reward verification — ✅ Done
- ✅ submitwork rate limits/batching, persistent pool DB (`pool_state.json`
  + journal/unapply), generatetoaddress guard (nblocks cap + 6/min limit)
- ✅ Stratum: solo mode (bare address) + pool mode (`<addr>@pool`) with
  per-session **vardiff** (~1 share/5s target, x4 step clamp, pushed via
  `mining.set_difficulty`), share credit pro-rata via `node.pool`,
  stale-job share rejection, block→tip-checked pool payout
- ✅ GBT `proposal` capability; stratum_miner `--pool` client + share grind
- ✅ Mining adversarial coverage: bad-PoW/coinbase/reorg tests
  (`test_adversarial.py`), pool pro-rata/journal/reorg tests,
  stratum auth/pool/vardiff tests (11). Report: MINING_SECURITY_REPORT.md
- ✅ GBT `proposal` + **`longpoll`**: `getblocktemplate` accepts
  `{"rules":["longpoll"],"longpollid":…}` and holds ~60s until tip/mempool
  changes — miners stop hashing stale templates (verified: returns ~1.5s
  after a new block, echoes longpollid)

## Phase 6 — PoS validator & staking security — 🟡 Partial
- ✅ v1 landed (`alpha/pos.py`, 2026-11-24): OP_RETURN validator registry,
  CLTV-stake bond weight, domain-separated ECDSA attestations, stake-weighted
  2/3 checkpoint quorum, `Blockchain.finality_guard` reorg protection,
  equivocation slashing, journal/undo + JSON persistence, `posvote` P2P
  message, RPC (`posinfo/posvalidators/posvotes/posfinality/posevidence/
  posregister/posvote`). 10 regression tests. Enabled on regtest+testnet;
  **mainnet flag OFF pending 6b/audit**.
- ✅ v2 landed (`alpha/pos.py`, 2026-11-25): everything in v1 plus
  **committed in-block attestations** (POSV OP_RETURN, reorg-journaled),
  **consensus-enforced reward split** (`validator_pool_spk` +
  5%/20% bps params — off until pool spk is set), **slash confiscation
  accounting** (`confiscated_sats`), inactivity tracking, unbonding-delay
  weight exclusion. 19 PoS tests.
- ✅ 6d landed (2026-11-25): **POSBOND consensus bonds** (bare-CLTV,
  anyone-can-spend-after-unlock but consensus-restricted to owner/pool),
  **on-chain bond seizure** for slashed validators (effective at unlock),
  **committee sampling** (`pos_committee_size`, deterministic rotation),
  **consensus reward split live on TESTNET** (`validator_pool_spk` set,
  pool key in gitignored `testnet_pool.key`), `pool_share()` single-source
  for miner+consensus. 26 PoS tests.
- ✅ 6e landed (2026-11-25): **delegation** (POSBOND delegate pubkey —
  weight follows delegate, funds stay with funder, delegated bonds
  seized on delegate slash) and **reward accounting** (epoch pool
  inflow → pro-rata voter rewards, journaled + persisted; wallet
  distribution still ops-side). Fuzz harness clean at 100k×4;
  benchmark report with real numbers (ECDSA ~404/s is the known
  bottleneck → parallel sig-verify next).
- Remaining: instant seizure (script-level slash flag), on-chain
  reward claims/distribution, validator key rotation product,
  long-range/partition recovery spec, mainnet pool spk + committee
  decision, parallel sig-verify, audit (Phase 15).

## Phase 7 — Exact 21M supply enforcement — 🟡 Partial
- Consensus-level supply invariant tests at every height
- Reward-split accounting (95/5, 80/20) verification
- Supply audit report + property tests

## Phase 8 — High-performance execution — 🟡 Partial
- Profile first (no fabricated numbers); parallel sig-verify accelerator,
  conflict detection, UTXO cache, batched DB writes
- PERFORMANCE_BENCHMARK_REPORT.md with real measurements
- EVM evaluation doc (decision: likely no-EVM)

## Phase 9 — Wallet & key-management security — 🟡 Partial
- Crypto backend swap (coincurve/cryptography/argon2; @noble on JS)
- Encrypted-only seed persistence; BIP39+BIP44+change; PSBT fixes
- Owned-UTXO index; fee estimator; tx-review UX on all clients
- WALLET_SECURITY_TEST_REPORT.md

## Phase 10 — Explorer, RPC & REST APIs — 🟡 Partial
- ✅ txindex spend-side fix (spent value via `utxo_txout_lookup`);
  O(1) intra-block lookups; sensitive-method ACL + `--no-sensitive-rpc`;
  RPC + REST rate limits; full public API guide (`website/api.html`)
- ✅ API_SECURITY_REPORT.md
- Remaining: versioning policy, public-endpoint hardening review

## Phase 11 — Multi-product ecosystem — 🟡 Partial
- Products as hardened modules: Wallet, Explorer, Mining, Validator, DEX,
  Payments, Dev Platform; each with tests + docs + security review
- Indexer reorg-consistency harness across all meta-protocols
- DEX architecture doc (token registry, pools, OHLCV, slippage)

## Phase 12 — Website redesign & SEO — 🟡 Partial
- New design system + all 21 pages; responsive/a11y verification at
  360–2560px; SEO_AUDIT.md, SEO_METADATA_MAP.md, sitemap, robots
- Admin dashboard (auth + MFA + RBAC)
- WEBSITE_SECURITY_REPORT.md

## Phase 13 — Adversarial testing & performance optimization — 🟡 Partial
- Consensus attacks, double-spend, eclipse, pool fraud, validator
  equivocation, wallet theft sims, API/DB/website attacks, fuzzing,
  load testing, dependency scanning, static analysis
- SECURITY_AUDIT_REPORT.md + component test reports

## Phase 14 — Public testnet — 🟡 Partial
- Deploy testnet (new params); faucet; monitoring; backup/DR runbooks;
  install/ops guides; soak period

## Phase 15 — Independent audit & mainnet readiness — ⬜ Pending (external audit gate)
- External security audit (real firm — budget + scope)
- MAINNET_READINESS_CHECKLIST.md; fix all criticals; signed release;
  mainnet launch approval gate

---

## Cross-phase rules
- `CHANGELOG.md` updated every phase; breaking changes documented.
- No feature marked complete without executed tests (results recorded).
- No fabricated stats/perf/audit claims anywhere (code, site, docs).
- Stablecoin issuance stays postponed; bridges deferred; Trust Wallet claim
  only after provider acceptance.
