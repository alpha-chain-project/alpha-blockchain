# MAINNET_RISK_REGISTER.md — ALPHA Blockchain

Live mainnet · height ~204,754 · assessed 2026-12-16. Likelihood/Impact: L/M/H.

## 🔴 Critical

| ID | Risk | L | I | Evidence / Mitigation |
|---|---|---|---|---|
| R1 | **51% attack / chain takeover** | M | CATASTROPHIC | ~281 kH/s network hashrate — attack cost trivially low. Only 2 seeds. *Mitigation: grow hashrate+peers (Phase 1); PoS finality adds stake-weighted check (activates 210,240)* |
| R2 | **VPS single point of failure** | M | HIGH | Mining+pool+web+validator on one box; hardware loss stalls issuance until AWS promoted. *Mitigation: Phase 1 failover drill + secondary stratum* |
| R3 | **Consensus param regression** | L | CATASTROPHIC | Schedules are height-aware; any edit risks invalidating historical blocks. *Rule: no consensus edits without approval + full replay test* |

## 🟠 High

| ID | Risk | L | I | Evidence / Mitigation |
|---|---|---|---|---|
| R4 | **PoS pool gate at 210,240 untested** | M | HIGH | Coinbase must pay `validator_pool_spk` from that height; if miner template/payout path wrong → rejected blocks or lost rewards. *Action: staging dry-run before gate (~5,500 blocks ≈ 7-8 days at 120s)* |
| R5 | **No monitoring/alerting** | H | MED | Silent failures possible (as miner bug showed — overnight zero coins went unnoticed). *Phase 0 monitoring* |
| R6 | **No automated backups** | M | HIGH | Datadir loss → bootstrap restore only (works, but slow+manual). *Phase 0 encrypted backups* |

## 🟡 Medium

| ID | Risk | L | I | Note |
|---|---|---|---|---|
| R7 | Bootstrap snapshot staleness | M | MED | Manual 36.9MB snapshot ages; new nodes fall back to slow genesis sync |
| R8 | Validator+miner co-located | M | MED | Shared CPU/disk; validator on same VPS as pool |
| R9 | Public `scantxoutset` CPU cost | M | MED | Capped+cached+rate-limited but still abusable at scale |
| R10 | Only 2 P2P seeds | M | MED | Partition/eclipse exposure thin |
| R11 | CI without test gate | M | MED | Bundle could ship with broken tests |
| R12 | Dependabot 69 alerts untriaged | M | LOW-MED | Mostly CI deps; needs review |

## 🟢 Low / monitored

| ID | Risk | Note |
|---|---|---|
| R13 | Web wallet XSS | Add CSP/SRI headers |
| R14 | Mobile no biometric gate | SecureStore ok; add app-lock |
| R15 | Rate limits per-process | Reset on restart; acceptable now |
| R16 | Mempool near-empty | Pre-adoption, not a defect |
| R17 | stratum.secret rotation coordination | Miners' env must match — documented |

## Trigger watchlist
- **Height 210,240** — PoS pool coinbase enforcement begins (countdown active)
- First post-activation retarget — watch difficulty math
- Any release tag — verify test gate runs first (after Phase 0)

## Residual acceptance
Items R1/R2 are **economic/operational**, not code defects — they improve with adoption and Phase 1 infra work. No known correctness bug in consensus, wallet, or accounting.
