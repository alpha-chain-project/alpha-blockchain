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

### Breaking changes
- None yet (audit/planning phase only — no code modified).
