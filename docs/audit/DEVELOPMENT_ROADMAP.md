# DEVELOPMENT_ROADMAP.md — ALPHA Blockchain Ecosystem

Phases per Master Directive. **Nothing below is implemented — all awaits approval.** Ordered by risk: zero-consensus-impact first, consensus-touching last and gated.

## Phase 0 — Safety net (no consensus, no prod risk)
- [ ] Add `python -m unittest` gate to release workflows before bundle build
- [ ] Monitoring: per-service health checks (node height advancing, peers>0, stratum shares, web 200), alert channel
- [ ] Automated encrypted datadir backup + documented restore drill
- [ ] Bootstrap snapshot auto-refresh job (weekly, from VPS tip)
- [ ] Triage Dependabot's 69 alerts (CI deps first)

## Phase 1 — Network resilience
- [ ] 2+ additional public seed nodes (community or cheap VPS)
- [ ] AWS failover DNS cutover runbook + one live drill
- [ ] Secondary stratum endpoint (AWS) — requires pool_state sync design
- [ ] Firewall audit + network segmentation doc

## Phase 2 — Universal Node Agent (desktop/mobile controller)
- [ ] Design: single agent supervising 4 modules — Miner / Node / Validator / Monitor — each independently start/stop, Start-All/Stop-All, auto-restart on recoverable crash, logs, safe update+rollback
- [ ] Hardware/OS compat checks; CPU/RAM/disk/network telemetry
- [ ] Real status only: hashrate+shares from miner, height+peers from node, checkpoint participation from validator — **no fake metrics**
- [ ] Validator keys stay local — never transmitted to any backend

## Phase 3 — Device registration & monitoring backend
- [ ] Opt-in device registry: Device ID, short-lived pairing code, rotating device token, owner association, heartbeat/telemetry, rename/revoke
- [ ] Authenticated gateway → node RPC: **whitelist read methods only**, keep RPC localhost-bound
- [ ] Never monitor unregistered devices; report process state, not CPU-inferred mining

## Phase 4 — Android app (production)
- [ ] Sections: Home, Mining, Device Tracker, Wallet, Node, Validator, Explorer, More/Settings
- [ ] Local signing, balance+history, real mining status, device pairing, node/validator status, notifications
- [ ] Android foreground-service + battery/thermal compliance — no "unlimited background" claims

## Phase 5 — Desktop software (Win+Linux installers)
- [ ] Universal Node Agent packaging: module controls, logs/diagnostics, pairing, update/rollback
- [ ] No placeholder UI — every control wired to real process state

## Phase 6 — Backend & APIs
- [ ] Auth, pairing/revocation, telemetry ingest, mining stats, node/validator status, notifications, explorer data
- [ ] Restricted authenticated gateway in front of node RPC

## Phase 7 — Website & explorer
- [ ] Keep all working pages; add: agent downloads, validator info, API docs, release notes
- [ ] Every live value from real API — no static fakes

## Phase 8 — Infrastructure hardening
- [ ] Monitoring stack + alerting; encrypted backups; recovery runbooks
- [ ] Segmentation: web/API vs consensus vs validator hosts where feasible

## Phase 9 — Consensus-gated items (explicit approval required, height-gated only)
- [ ] **PoS pool activation 210,240** — dry-run coinbase path on testnet/staging BEFORE gate; verify miner template + pool payout end-to-end
- [ ] Any param/schedule change — proposals only, never retroactive

## Testing matrix (Phase 10, continuous)
unit · integration · consensus regression · historical replay · reorg · payout · wallet recovery · PQ sigs · API auth · pairing/revocation · crash recovery · backup restore · installer smoke — all in CI gate from Phase 0 onward.

## Sequencing rule
Approve Phase 0–1 first (pure ops, zero chain risk). Phases 2–6 build the ecosystem on top. Phase 9 items touch consensus and require separate, explicit sign-off per change.
