# Security Audit Report — Alpha Blockchain

**Master index.** This document consolidates every security review in the
repository into the report structure the project spec requires. Domain
details live in the linked component reports; this file is the single
entry point for auditors and integrators.

> **Honesty note:** all findings below are from **internal static review
> and test evidence**. No independent third-party audit has been
> performed yet — that is Phase 15 and is tracked in
> `AUDIT_READINESS.md`.

## Report map (spec §15 names → repository documents)

| Spec report | Repository document | Status |
|---|---|---|
| `SECURITY_AUDIT_REPORT.md` | **this file** | Living index |
| Mining security test report | `MINING_SECURITY_REPORT.md` | Done — adversarial suite in `tests/test_adversarial.py` |
| Wallet security test report | `WALLET_SECURITY_REPORT.md` + `tests/test_wallet_encryption.py` | Done |
| Validator (PoS) security report | `VALIDATOR_SECURITY_REPORT.md` + `tests/test_pos.py`, `tests/test_staking.py` | Done |
| API security report | covered in `SECURITY_RISK_REPORT.md` (RPC surface, rate limits, cookie auth) | Done |
| Website security report | `SEO_AUDIT.md` + alphaweb rate-limit/CSP review in `SECURITY_RISK_REPORT.md` | Done |
| Performance benchmark report | `PERFORMANCE_BENCHMARK_REPORT.md` | Done — real measurements |
| Threat models | `THREAT_MODELS.md` | Done |
| Risk register | `SECURITY_RISK_REPORT.md` | Living — findings C/H/M/L with actions |
| Audit evidence pack | `AUDIT_EVIDENCE.md` | Done — reproducible test commands |
| Audit readiness checklist | `AUDIT_READINESS.md` | Living — Phase 15 gate |

## Consolidated findings summary

From `SECURITY_RISK_REPORT.md` (full detail there):

| Sev | Finding | Status |
|---|---|---|
| C-1 | Plaintext secrets in working tree (`_vps.py`, `community_main.json`) | Mitigated — gitignored; **rotation still pending (user action)** |
| H-1 | Wallet seed/keys plaintext at rest by default | Mitigated — `encrypt()` + encrypted-blob tests; docs advise opt-in |
| H-2 | Custom cryptography (secp256k1, Schnorr, AES) | Mitigated — BIP32/BIP39/BIP143/BIP341 vectors + fuzz tests; external audit pending |
| H-3 | Eclipse/Sybil via naive addr gossip | **Fixed this cycle** — `alpha/addrman.py` (group diversity, feelers, bucket scoring) + inbound cap in `alpha/net.py`, 12 tests |
| M-* | RPC exposure, rate limits, cookie auth | Mitigated — localhost bind default, `SENSITIVE_METHODS` gating |
| M-* | Mempool DoS | Mitigated — package limits, eviction policy, CPFP-aware template selection |

## New attack-surface changes (this release cycle)

| Change | Security review |
|---|---|
| `alpha/addrman.py` + feeler connections | Reviewed: no outbound connects on addr gossip (pool-only), /16 + ASN-group diversity caps, feeler probing for stale entries, public-IP filtering incl. multicast/reserved |
| Pruned-node RPC (`pruneblockchain`) | Reviewed: added to `SENSITIVE_METHODS`; `getblock`/`getblockheader` return honest pruned-body errors, not fake data |
| BIP39 mnemonic (`alpha/bip39.py`) | Reviewed: checksum-verified, constant-time compare, passphrase support; vectors from official BIP39 test suite |
| Market-data API (`alpha/market.py`, `/api/*`) | Reviewed: read-only index built from consensus-verified block data; rate-limited public routes |
| Payments/invoices (`escrow.py`, RPC) | Reviewed: invoice status public endpoint exposes only payment state, no keys; sensitive RPCs gated |
| Node operator dashboard (`/dashboard`, `/api/peers`, `/api/bans`) | Reviewed: read-only status endpoints, localhost RPC cookie auth unchanged, no admin/control surface added |
| CPFP package selection (`alpha/miner.py`) | Reviewed: ancestor-feerate ranking with dependency-ordered inclusion; weight limits enforced per package |
| Wallet integration kit (`docs/WALLET_INTEGRATION.md`, `docs/wallet_vectors.json`) | Reviewed: vectors generated from code, no secrets; doc explicitly disclaims unconfirmed vendor support |

## Verification

- `python -m unittest discover -s tests` — full suite (see `AUDIT_EVIDENCE.md`
  for the exact command and expected count)
- `python tools/export_wallet_vectors.py` — regenerates integration vectors
- Fuzz/property tests: `tests/test_adversarial.py`, script-verifier fuzz

## Outstanding before mainnet (Phase 15)

1. **Independent external audit** — required; see `AUDITOR_BRIEF.md` /
   `AUDITOR_OUTREACH.md` for the engagement package.
2. **Secrets rotation** — VPS SSH password, any exposed keys
   (`SECURITY_RISK_REPORT.md` C-1).
3. Reproducible-build / release-signing verification for binary
   distribution (CI workflow exists; signing keys TBD).
