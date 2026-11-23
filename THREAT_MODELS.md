# Threat Models — Alpha Blockchain (Phase 2)

One section per component. Each lists assets, adversaries, threats, existing
defenses, gaps, and required mitigations/tests. Severity uses C/H/M/L.

---

## TM-1. Consensus (L1 PoW chain)

**Assets:** UTXO set integrity, issuance schedule, fork choice, script validity.
**Adversaries:** malicious miners, modified clients, eclipse-assisted attackers,
buggy indexers.

| Threat | Existing defense | Gap | Mitigation |
|---|---|---|---|
| Invalid block accepted | Full `add_block` validation | Reorg/undo bug (H-3) | Fix + reorg tests |
| Over-issued subsidy | `reward ≤ subsidy+fees` | No chain-level supply assertion | Add `issued ≤ MAX_MONEY` per connect |
| Script consensus deviation | Faithful port | Schnorr leaf/version gaps; missing tx-count caps | M-1 fixes + Core vectors |
| Timestamp/MTP manipulation | 2h future limit, MTP | Current-block MTP deviation | Parent-MTP fix |
| Fake witness commitment | BIP141 check | — | vector tests |
| Long-range/weak-sync | checkpoints (only to h=3000) | Checkpoints assume Bitcoin schedule | Regenerate for new params; extend or rely on PoS finality |

**Tests required:** invalid-block corpus, reorg property tests, supply-cap
property tests, script/tx vector runners, differential vs Bitcoin Core on
shared vectors.

## TM-2. Mining

**Assets:** block rewards, pool share accounting, template integrity.
**Adversaries:** fake-share submitters, withholding miners, DoS via RPC.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Over-claim reward | consensus check | — | regression tests |
| Fake shares | hash-verified | none by design | keep + tests |
| Share replay/dedup | per-workid `seen` | workid cache in-memory, unbounded-ish | persist + cap |
| CPU DoS via submitwork | none at RPC | **no rate limit/batch cap (H-5)** | rate limit + max batch |
| generatetoaddress DoS | none | unlimited grind (M-3) | restrict/rate-limit |
| Pool credit loss on restart | none | in-memory only (MS-2) | SQLite persistence |
| Extranonce → invalid blocks | none | unbounded scriptSig growth (MS-4) | fixed-size extranonce |

**Tests:** see MINING_SECURITY_REPORT.md §3.

## TM-3. PoS validators (L2 — new)

**Assets:** validator bonds, reward pool share, finality.
**Adversaries:** fake stake, equivocation, vote replay, set manipulation,
quorum loss, long-range attacks.

Full matrix in VALIDATOR_SECURITY_REPORT.md. Key additions:
- Vote messages need domain separation + `(chain_id, height, checkpoint,
  set_id, epoch)` binding; dedup per `(validator, height)`.
- Slashing evidence must be objectively verifiable (two valid sigs) — no
  subjective slashing.
- Finality must be consensus-enforced, not indexer-enforced.
- Safe-mode spec for quorum loss; fail-closed on conflicting finality.

**Tests:** equivocation evidence verification, vote replay across epochs,
set-transition determinism, quorum-loss simulation, partition simulation,
reward-sum conservation property.

## TM-4. Wallet / keys

**Assets:** seed phrases, private keys, signed tx authorization.
**Adversaries:** device theft, malware, malicious dApps/phishing, XSS,
insider RPC access, supply-chain (npm/pip).

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Seed-at-rest theft | opt-in encryption | **plaintext default (WS-1)** | encrypted-only storage |
| Custom-crypto bug | self-tested | unaudited, duplicated JS | audited libs |
| Browser wallet exfil | none | custom JS + web storage (WS-3) | harden or watch-only |
| Unauthorized signing | cookie auth | RPC method ACL absent | method tiers |
| Wrong-network signing | params HRP | verify UI shows network | tx-review screen |
| Fee manipulation | heuristic fee | no preview/confirm | PSBT preview + confirm |
| Supply-chain | none formal | unpinned deps, no audit CI | pin + `npm/pip audit` + lockfiles |

**Tests:** key-extraction attempts, tampered wallet.json, wrong-network sign,
fee edge cases, replay, encryption KATs, restore drills.

## TM-5. P2P network (L0)

**Assets:** node availability, bandwidth, chain view accuracy.
**Adversaries:** eclipse attackers, Sybil, spam, partitioners.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Eclipse | seeds, headers-first | no header PoW check pre-getdata; no peer scoring | M-5 |
| Self-connect | none | nonce unchecked | add check |
| addr-flood steering | addr cap 2000 | no diversity buckets | per-/16/ASN limits |
| Message floods | 32MB msg cap | no per-peer rate limit | token bucket per peer |
| LAN beacon spoof | same-network-name check | unauthenticated UDP | document; optional HMAC |
| Partition | — | no recovery spec | L2 finality + reconsider flow |

**Tests:** eclipse simulation (regtest mesh), malformed-message fuzz, addr
spam, partition heal.

## TM-6. RPC / REST APIs

**Assets:** wallet control, node control, data integrity.
**Adversaries:** local malware, SSRF via web proxy, auth bypass, DoS.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Auth bypass | cookie Basic | `==` compare not constant-time; single factor | `compare_digest` + ACL tiers |
| Sensitive-method abuse | none | all methods same cred | wallet/admin tier |
| DoS | localhost bind | O(chain) scans; unbounded body; submitwork | indexing + limits |
| Info leak | generic-ish errors | `str(e)` passthrough | sanitize externally |
| CSRF | non-browser auth | n/a for cookie; web forms POST to support only | keep support endpoint sanitized |

**Tests:** auth fuzz, method-ACL enforcement, rate-limit verification,
malformed JSON, oversized bodies.

## TM-7. Data / databases

**Assets:** chain data, indexes, wallet file, tickets DB.
**Adversaries:** corruption, injection via indexed payloads, rollback attacks.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Indexer rollback divergence | journals | buggy `unapply` paths | transactional journals + reorg harness |
| SQL injection | parameterized? | verify all f-strings into SQL | audit + parameterized only |
| Payload-driven crashes | parsers | OP_RETURN payloads → indexers | fuzz indexers with adversarial payloads |
| Wallet file tamper | CBC no MAC | malleable | add MAC/HMAC |
| Snapshot trust | assumeutxo hook | base hash unverified | verify vs finalized checkpoint |

**Tests:** reorg-consistency property tests per indexer; SQL-injection corpus;
corrupted-DB recovery.

## TM-8. Website / web app

**Assets:** user funds (web wallet), reputation, SEO integrity.
**Adversaries:** XSS, phishing clones, supply-chain (CDN/npm), MITM.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| XSS | `esc()` helper in app.js | audit every sink in new site | CSP + escaping review |
| Wallet theft via web | — | custom crypto + storage | hardened build or watch-only |
| Fake stats/claims | live `/api` | must keep honesty labels | no fabricated data rule |
| Supply-chain | none | unpinned frontend deps | lockfile + audit |
| Clickjacking | none seen | add `X-Frame-Options`/CSP | headers in alphaweb/nginx |

**Tests:** XSS corpus on all inputs, dependency audit, responsive/a11y checks.

## TM-9. Deployment / ops / supply-chain

**Assets:** VPS, signing keys, release binaries, CI.

| Threat | Defense | Gap | Mitigation |
|---|---|---|---|
| Secrets in repo | .gitignore | **live secrets on disk (C-1)** | rotate + purge + secrets manager |
| Unsigned binaries | optional Azure signing | not default | enable signing or ship SHA256+GPG |
| HTTP bootstrap MITM | none | plain HTTP tarball | HTTPS + verify or remove |
| CI compromise | GitHub Actions | PyInstaller build | pin actions, least-privilege token |
| Insider/admin abuse | cookie only | no RBAC/MFA concept | admin dashboard + MFA (Phase 12) |
| Dependency CVEs | none | no scanning | `pip-audit`/`npm audit` in CI |

**Tests:** deploy script dry-runs, restore drills, signing verification.

## TM-10. Multi-product ecosystem (indexers)

**Assets:** user balances/reputations as *displayed* (non-consensus).
**Adversaries:** malicious OP_RETURN payloads, reorg exploits, parser bugs.

- Every indexer must survive arbitrary reorgs (harness required).
- Actor attribution must not be spoofable for value-moving ops (M-7).
- Oracle/AI data must be labeled "publisher claims."
- Payments/invoices: prefer script-verifiable designs over indexer-trust.

---

## Cross-cutting requirements (all components)

- Fail closed on consensus ambiguity; fail safe (freeze+alert) on finality
  anomalies.
- No secrets in source/history/logs; env/secret-manager only.
- Every consensus change ships vectors; every indexer ships reorg tests.
- Dependency pinning + vulnerability scanning in CI from Phase 4 onward.
- `SECURITY.md` disclosure process + `CHANGELOG.md` maintained.
