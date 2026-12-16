# INFRASTRUCTURE_AUDIT.md — ALPHA Blockchain

Read-only. Live state inspected via SSH/systemctl/curl on 2026-12-16.

## 1. Hosts (verified)

### VPS — `68.178.163.58` (primary)
- User `alphabetin`, SSH-key auth only ✅
- Code: `/home/alphabetin/alpha-v2/` (deployed via `git archive` → scp → extract)
- Datadirs: `alpha-mainnet-data`, `alpha-validator-data`
- Services (user systemd, auto-restart):
  - `alpha-mainnet.service` — node :8333 P2P, :8332 RPC(local), stratum :8335
  - `alpha-mainnet-miner.service` — stratum_miner → pool, payout `alpha1qvlv…`
  - `alpha-validator.service` — node :8343/:8342, `--connect 127.0.0.1:8333`
  - `alphaweb-v2.service` — site+API :8090 behind nginx
- TLS: Let's Encrypt — alphacoin.network + www + sslip.io
- Secrets on host: `stratum.secret`, `mainnet_pool.key`, `miner-mainnet.env` — all gitignored ✅

### AWS — `3.105.43.51` (seed2)
- User `ubuntu`, key `D:\aws-main-key.pem`
- Services: `alpha-seed2.service` (node, `--connect 68.178.163.58:8333`), `alphaweb-seed2.service` (:8090)
- Datadir `/home/ubuntu/alpha-mainnet-data`
- nginx :443 alphacoin conf present — **failover-ready but DNS still points at VPS**

## 2. Network map (verified)

```
:443 alphacoin.network ─► VPS nginx ─► alphaweb :8090 ─► RPC :8332 (localhost)
:8333 P2P ◄──► VPS node ◄──persistent──► AWS seed2 node
:8335 stratum ◄──► VPS node ◄── PC/browser/mobile miners
AWS :443 ── nginx conf live, DNS NOT yet switched (deliberate)
```

## 3. Deploy pipeline

`git archive HEAD | ssh … tar -x` → `systemctl restart <unit>` (~30s). Node replay of ~205k blocks ≈ 1–4 min on restart — blocks continue via AWS seed but hashrate dips during VPS restart.

## 4. CI/CD (verified)

- `.github/workflows/release.yml` — tag `v*` → raw binaries
- `release-build.yml` — PyInstaller bundles, 4 OS targets:
  - Windows zip, Linux tar.gz, macOS arm64 native, **macOS x86_64 via Rosetta** (standalone-CPython; `cryptography==48.0.1` pinned for universal2 wheel)
- v1.0.8 all-green; artifacts → GitHub release + both servers' `website/downloads/`
- `downloads.html` links verified 200; stale x86_64 bundle removed when CI couldn't produce it
- **Gap:** tests do NOT run as a gate inside release workflows (run manually — 212 green)

## 5. Backups / DR — current state

| Item | State |
|---|---|
| Automated datadir backup | ❌ none |
| Bootstrap snapshot | ✅ `bootstrap.tar.gz` 36.9MB on site — but **manually built, will stale** |
| Snapshot restore path | ✅ verified locally (height 203,997 load) |
| AWS failover | 🟡 node+web ready; DNS/manual cutover untested end-to-end |
| Encrypted offsite backup | ❌ none |

## 6. Findings

| # | Finding | Severity |
|---|---|---|
| 1 | **Single-VPS mining+pool+web** — hardware failure stalls chain until AWS promoted | 🔴 |
| 2 | No monitoring/alerting/metrics on any service | 🟠 |
| 3 | No automated backups; datadir loss = bootstrap restore only | 🟠 |
| 4 | Bootstrap snapshot manual — staleness grows with chain | 🟡 |
| 5 | CI lacks test gate before bundle build | 🟡 |
| 6 | Only 2 P2P nodes total; thin seed set | 🟡 |
| 7 | Validator service co-located on mining VPS — load/attack surface shared | 🟡 |
| 8 | Dependabot: 69 flagged vulns (CI deps) — untriaged | 🟢 |
| 9 | systemd user services on VPS vs system services on AWS — inconsistent | 🟢 |
| 10 | Firewall/segmentation: only SSH+web+P2P+stratum needed — audit ufw/nftables rules (not inspected this pass) | 🟡 |

## 7. Recommended target architecture (Phase 9 input — NOT implemented)

```
                 ┌── Cloudflare (WAF/CDN/DDoS) ──┐
                 ▼                              │
   alphacoin.network :443 ─► VPS alphaweb :8090 ┘
        failover DNS ─► AWS alphaweb-seed2 :443

   P2P mesh: VPS node ◄──► AWS seed2 ◄──► +2 community seeds (future)
   Stratum:  VPS :8335 primary + AWS :8335 secondary (same secret, shared pool_state sync TBD)
   Backups:  nightly encrypted datadir snapshot → object storage, 7-day retention
   Monitoring: node_exporter-style agent → uptime/height/peer/hashrate alerts
```

**Hard rule preserved:** never run same validator signing identity on two machines concurrently.
