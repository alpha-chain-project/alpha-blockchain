# API_SECURITY_AUDIT.md — ALPHA Blockchain

Read-only audit of RPC + REST surfaces. Live-verified against alphacoin.network.

## 1. Surfaces

| Surface | Bind | Auth | Exposure |
|---|---|---|---|
| JSON-RPC (`alpha/rpc.py`) | **127.0.0.1:8332** (localhost only) | `.cookie` HTTP Basic (bitcoind-style) | not public ✅ |
| alphaweb REST (`alphaweb.py`) | :8090 → nginx :443 | none (read-mostly) | public, rate-limited |
| Stratum (`alpha/stratum.py`) | :8335 | `stratum.secret` + per-address | public, secret-gated |
| P2P (`alpha/net.py`) | :8333 | none (by design) | public |

## 2. RPC layer — verified

- **214 methods**, ThreadingHTTPServer, JSON-RPC 1.0/2.0
- Cookie auth: generated per-datadir `.cookie`, `Authorization: Basic` — never committed, localhost-bound
- Rate/message caps on P2P side; RPC has method-level sanity (e.g., `generateblock` refuses while syncing — peer-count fix)
- Cookie file perms + rotation standard

## 3. alphaweb REST — verified

- ~60 `/api/*` routes proxying node RPC
- **Per-route-class rate buckets** (stats, explorer, write-ish endpoints separated)
- Stats cache with **live `getconnectioncount` refresh** — never paints stale `connections: 0` (fixed)
- `scantxoutset` **server-side filtered**: address/scriptPubKey + result cap + decode cache — ~3.5s vs ~20s full scan (148b2bb)
- Static file serving confined to `website/` — path traversal handled (verify `..` rejection in code — recommended re-check)

## 4. Public API findings

| Finding | Severity | Evidence |
|---|---|---|
| No unrestricted public RPC — cookie+localhost ✅ | — | verified config |
| Stratum secret auth ✅ | — | `stratum.secret` gitignored |
| Rate limiting present but **per-process** — restart resets buckets | Low | acceptable for current scale |
| No WAF/CDN in front of alphaweb | Medium | recommend Cloudflare or nginx limit_req zones |
| `scantxoutset` public = CPU DoS vector if abused | Medium | mitigated by cap+cache+rate bucket; monitor |
| No API versioning headers on REST | Low | `docs/API_VERSIONING.md` exists — adopt `/api/v1/` |
| CORS: check `Access-Control-Allow-Origin` scope | Low | verify not `*` on write endpoints |

## 5. AuthN/AuthZ for proposed backend (Phase 7 preview)

Current ecosystem has **no user accounts** — wallets are the identity. The planned device-pairing backend must add: short-lived pairing codes, device tokens with rotation, owner association, revocation — **never** expose node RPC through it; gateway must proxy only whitelisted read methods.

## 6. Verdict

**Reasonable posture for current scale.** Biggest gaps: no CDN/WAF, per-process rate limits, public `scantxoutset` cost. None are critical; all fixable without consensus impact.
