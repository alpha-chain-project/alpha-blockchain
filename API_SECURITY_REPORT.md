# API Security Report — Alpha Blockchain (Phase 10)

Scope: JSON-RPC server (`alpha/rpc.py`), public REST layer (`alphaweb.py`),
address/tx index (`alpha/txindex.py`), mining RPC surface
(`getwork`/`submitwork`/`getblocktemplate`/`submitblock`/`generatetoaddress`),
stratum gateway (`alpha/stratum.py`).

All findings verified against code; test evidence cited per section.
Suite at time of writing: **162 tests, 0 failures** (1 skip).

---

## 1. Authentication & transport

| Control | Status | Detail |
|---|---|---|
| RPC auth | ✅ | bitcoind-style `.cookie` HTTP Basic auth; `make_cookie`/`get_cookie` in `alpha/rpc.py`. No cookie configured → **fail-closed** (every request 401), never open. Credential compare is `hmac.compare_digest` (constant-time). |
| Auth bypass | ✅ tested | Requests without `Authorization` are rejected before dispatch (`make_handler._authorized`). |
| Transport | ⚠️ known | RPC binds `127.0.0.1` by default; remote exposure requires explicit `--rpcbind` + operator TLS/proxy. Documented in `OPS_RUNBOOK.md`. |
| Public REST | ✅ | `alphaweb.py` is the only internet-facing API surface; it proxies whitelisted read methods only and never exposes wallet/signing RPCs. |

## 2. Method ACL tiers

- `SENSITIVE_METHODS` (`alpha/rpc.py:159`): `dumpprivkey`, `importprivkey`,
  `encryptwallet`, `walletpassphrase*`, `stop`, `setpooladdress`,
  `pruneblockchain`, `dumpmnemonic`, `importmnemonic`, `generatetoaddress`,
  `generate`.
- Enforcement: `--no-sensitive-rpc` flag disables the entire tier at startup;
  per-call gate in the dispatcher.
- Everything else is authenticated-read or wallet-scoped — the cookie is the
  only credential, so **any local process that can read the datadir `.cookie`
  has full RPC access** (same trust model as bitcoind; documented limitation).

## 3. Rate limits & resource bounds

### JSON-RPC (`alpha/rpc.py`)

| Surface | Limit | Rationale |
|---|---|---|
| `getwork` | 1 template / 5 s / address; cache ≤64 workids | template generation is expensive |
| `submitwork` | ≤8,192 nonces/call; ≤30 submits/min/address; `seen` dedup ≤200k; stale-template share rejection | each nonce costs a sha256d — unbounded lists are a CPU DoS |
| `generatetoaddress` | nblocks 1–1000 cap; 6 calls/min | regtest/demo only, still gated as sensitive |
| `getblocktemplate` longpoll | ≤60 s hold, `ThreadingHTTPServer` | bounded; node stop breaks wait |

### Public REST (`alphaweb.py` `_RL_RULES`)

Per-IP sliding-window limits on every expensive route:
`minework` 12/min, `submitwork` 60/min, `broadcast` 20/min,
`address`/`utxos` 20/min (scantxoutset-backed), `balances` 10/min,
`search` 30/min, market reads 60/min, `support` 10/hour.
**Catch-all:** every `/api/*` route without a specific rule falls back to
120 req/min/IP — no unauthenticated route is unlimited.
Over-limit → HTTP 429. `_stats_cache` prevents stampedes on `/api/stats`.

Client-IP resolution trusts `X-Forwarded-For` **only** when the direct peer
is localhost (the nginx reverse proxy); remote clients cannot spoof it to
evade per-IP limits.

### Mempool / P2P (adjacent, Phase 8/13)

- Mempool capacity 50k entries + ancestor/descendant package limits (25/25,
  101k WU) — policy eviction, consensus untouched.
- P2P: inbound connection cap, per-peer rate limits, violation strikes → ban.

## 4. Mining-surface abuse resistance

- `submitwork` re-hashes every nonce server-side; pool shares only credit
  nonces meeting `pool_target` on a **fresh** template; block submissions run
  full `submit_block` consensus validation. Fake hashrate cannot mint rewards.
- Stratum (`alpha/stratum.py`): per-session extranonce, auth timeout,
  submit rate limit, buffer cap, vardiff (~1 share/5 s target, x4 step clamp);
  `@pool` shares credit via `node.pool` pro-rata, block pays out only if the
  block becomes tip (reorg-safe journal).
- Verified live on VPS regtest: pool-mode coinbase routing + share path
  unit-tested (`tests/test_stratum.py`, `tests/test_pool.py`).

## 5. Index & query layer

- `TxIndex` (SQLite `txindex.db`): per-block apply/unapply keeps it
  reorg-consistent; `addresshistory` serves explorer/wallet without scans.
- Spend-side rows now record the **actual spent value** via
  `utxo_txout_lookup` (`tests/test_txindex.py`, 3 tests).
- `scantxoutset`-backed REST routes are rate-limited per IP (above) — the
  most expensive read path cannot be hammered anonymously.

## 6. Honest limitations / residual risks

1. **Cookie = full control.** Any process reading `.cookie` owns the node.
   Mitigation is filesystem permissions + localhost bind; remote RPC should
   sit behind an authenticating proxy.
2. **No TLS on RPC itself** — rely on loopback or front proxy.
3. **Rate-limit state is in-memory** — resets on restart; sufficient vs.
   abuse, not vs. determined distributed attack (P2P layer has bans).
4. **alphaweb proxies with its own cookie** — if alphaweb's datadir access is
   compromised, REST exposes read APIs only (no signing methods reachable).
5. **Longpoll holds threads** — bounded at 60 s and ThreadingHTTPServer;
   many concurrent longpolls consume threads (documented, acceptable at
   current scale).

## 7. Test evidence

- `tests/test_adversarial.py` — 11 consensus attack cases.
- `tests/test_pool.py`, `tests/test_stratum.py` — pool accounting,
  pro-rata, reorg journal, vardiff, stale rejection.
- `tests/test_txindex.py` — spend-value indexing + reorg unapply.
- `tools/fuzz.py` — 100k×4 surface fuzz clean (deserializers, script,
  PoS payloads, P2P framing).
- Suite: **162 tests pass** (1 skip) as of this report.
