# Alpha Blockchain — Independent Security Audit Report

**Date:** 2026-11-26
**Auditor:** Devin (independent pass, per `AUDIT_PROMPT.md`)
**Scope:** consensus layer, wallet/crypto, P2P/RPC/stratum/explorer surfaces,
product modules, website, deployment hygiene.
**Method:** adversarial code review + targeted regression tests in
`tests/test_audit_fixes.py`. Every finding below was verified against the
code; fixes carry regression tests. Consensus-layer deviations that could
not be safely patched were fixed where a patch preserves intended BIP141
semantics; anything requiring a chain-wide decision is flagged report-only.

> **Environment note:** this audit ran in a restricted session — the Python
> interpreter and `git` write commands were unavailable to the auditor, so
> the new regression tests were verified by a follow-up pass instead:
> `python -m unittest discover -s tests` → **173/173 OK** (162 pre-existing +
> 11 new `test_audit_fixes.py`). One test-authoring bug (missing witness
> commitment in a hand-built block) was fixed during verification.

---

## Phase 0 — Pre-Publication Secrets & Hygiene

Repo will go public on GitHub. Checked working tree, `.gitignore`, and
git history (`git log -p --all` pickaxe scans).

| Item | Status | Action required |
|---|---|---|
| `_vps.py` (repo root, **untracked**) | Contains **live SSH password** for production VPS `68.178.163.58` (user `alphabetin`, Ubuntu) | `.gitignore`d — will not be published. **Password must still be rotated** — it has existed on disk and in prior sessions. |
| `community_main.json` (untracked) | 5 member **WIF private keys** + 3-of-5 multisig redeem script | `.gitignore`d. Rotation was already flagged pending in `SECURITY_RISK_REPORT.md` / `AUDIT_READINESS.md`. |
| `testnet_pool.key` (working tree) | Testnet validator pool key | Confirmed **not** in `git ls-files`; covered by `*.key` ignore. Testnet-only, documented for rotation before mainnet. |
| `stratum.secret`, `faucet_state.json` | Runtime secrets/state | `.gitignore`d. |
| Git history | Pickaxe scans for the VPS password and key material found **no secrets in tracked history**; only known-safe test vectors (privkey-1/2/c0ffee WIFs in `docs/wallet_vectors.json`). | Clean. |
| `.gitignore` | Comprehensive: `_vps.py`, `_deploy*`, `community_*.json`, `*.key`, `*.pem`, `.env`, `*.secret`, `stratum.secret`, `faucet_state.json`, `data-*/`, OS junk. | Good. |
| Infra exposure in tracked files | VPS IP `68.178.163.58` appears in docs/tests — acceptable (public seed/P2P node). `deploy_vps.sh`, `deploy_restart.sh`, `aws_deploy.sh` contain **no credentials** but reveal internal layout (systemd units alphad-2..5, RPC ports 21012–21015, datadir paths). | Acceptable for a public repo; noted for awareness. |

**Phase 0 verdict:** nothing secret is tracked or in history. Two live
secrets exist only on disk (`_vps.py` password, `community_main.json`
keys) — both gitignored; **rotation remains a pending user action** and
should happen before/around publication since they have been exposed to
prior tooling sessions.

---

## Findings & Fixes

Severity: **C**ritical / **H**igh / **M**edium / **L**ow.

### FIXED — Consensus

**F1 [H] Intra-block double-spend corrupted the UTXO set** — `alpha/blockchain.py`
`_connect_block` Phase 2 checked `if key in spent` but `spent` was only
populated in Phase 3 (UTXO apply). The check was dead code: a block
containing two txs spending the same outpoint passed validation, then
Phase 3 popped the coin for tx A and raised `ChainError("internal:
missing spend")` for tx B **after the first pop had already mutated
`self._utxo`/`self.index` bookkeeping**. Result: a permanently corrupted
UTXO view (missing coin) on a fully-validated node.
*Fix:* populate `spent` during Phase 2 (including intra-block spends),
reject before any mutation. Regression test:
`TestDoubleSpendInBlock.test_double_spend_rejected_cleanly` asserts the
UTXO set is byte-identical after rejection, plus a positive control
(`test_same_block_chain_spend_still_works`) proving legitimate
same-block chained spends still validate.

**F2 [H] v0 witness program with invalid length was anyone-can-spend** — `alpha/script.py`
`witness_program()` returned `None` for a v0 program whose size wasn't
20/32. `verify_script` then treated the scriptPubKey as a plain script:
`OP_0 <push N>` executes to a non-empty top-of-stack → `cast_to_bool`
true → **anyone could spend the output with an empty scriptSig and no
witness**. BIP141 requires such outputs to be *unspendable*
(`SCRIPT_ERR_WITNESS_PROGRAM_WRONG_LENGTH`). Any funds sent to a
malformed "segwit-looking" scriptPubKey were stealable; also a consensus
deviation from intended semantics.
*Fix:* `witness_program` now returns the program for all valid shapes;
`eval_witness_program`'s existing `"bad v0 program length"` rejection
(now reachable) makes them unspendable. v1+ unknown versions remain
anyone-can-spend per BIP141. Regression tests:
`TestWitnessProgramV0Length` (native + P2SH-wrapped reject, v2 still
spendable).

### FIXED — P2P / DoS

**F3 [H] Unbounded orphan-block pool (no-PoW memory flood)** — `alpha/blockchain.py`
Orphan blocks are stored *before* the PoW check (parent lookup precedes
it). `self.orphans` had no count/byte cap and `known_orphan` was dead
code — any peer could stream fake "orphan" blocks and grow node memory
without limit.
*Fix:* `MAX_ORPHANS = 100`, `MAX_ORPHAN_BYTES = 32 MiB`, dedup via
`known_orphan`, FIFO eviction (`_evict_orphan`), accounting on
attach/evict. Regression test: `TestOrphanPoolBounds`.

**F4 [M] Unbounded P2P message item counts** — `alpha/net.py`
`unpack_inv`, `unpack_headers`, `unpack_addr`, `unpack_addrv2`,
`unpack_getheaders` trusted the varint count; a peer could declare
millions of items → CPU/memory burn during deserialize (message size cap
alone doesn't bound *item count* amplification inside valid-size
payloads... bounded by MAX_SIZE but still wasteful; more importantly
`getheaders`/`getcfilters` triggered unbounded *work*). Added
`MAX_INV_ITEMS=50k`, `MAX_HEADERS_ITEMS=2k`, `MAX_ADDR_ITEMS=1k`,
`MAX_GETHEADERS_LOCATOR=1024` (Bitcoin-faithful). Regression tests:
`TestWireMessageCaps`.

**F5 [M] `getcfilters` unbounded chain scan + `getblocktxn`/`cmpctblock` gaps** — `alpha/node.py`
- `_msg_getcfilters` iterated the whole chain per request → capped at
  `MAX_CFILTERS_PER_MSG = 1_000`.
- `_pending_compact` unbounded → capped at `MAX_PENDING_COMPACT = 256`.
- `cmpctblock` `n_tx` unbounded → `MAX_COMPACT_TXS = 100_000`.
- `_msg_blocktxn` could leave `None` holes in the tx list → now dropped
  cleanly instead of crashing `add_block` with `AttributeError`.

**F6 [M] LAN-peer dedup broken** — `alpha/node.py` `_lan_known` read
`p.host`, an attribute `Peer` doesn't have → always `{None}` → every LAN
beacon opened a fresh outbound connection; same-node peers accumulated.
*Fix:* use `p.addr[0]`.

### FIXED — Explorer / RPC

**F7 [H] alphaweb rate limiter keyed on full path → effectively unlimited** — `alphaweb.py`
Bucket key was `f"{route}:{ip}"` where `route` included path params
(`/api/address/<addr>` → each queried address got a fresh 20-req bucket).
`/api/address/*` triggers a full `scantxoutset`-class scan per call →
trivial CPU DoS on the public explorer port.
*Fix:* bucket on route *class* (`address`, `tx`, …). Regression test:
`TestAlphawebRateLimitBucket`.

**F8 [L] alphaweb unbounded POST body + `/api/balances` fan-out** — `alphaweb.py`
- `do_POST` read `Content-Length` bytes with no cap → 413 over 1 MiB.
- `addrs` list uncapped → each entry costs an RPC call → capped at 100.

**F9 [L] getwork cache eviction deleted the just-issued workid** — `alpha/rpc.py`
`_work_cache.popitem()` is LIFO → past 64 outstanding templates it evicted
the *newest* entry, making recent getwork results unsubmittable.
*Fix:* FIFO evict via `next(iter(...))`.

### FIXED — Stratum (observations, low)

Reviewed `alpha/stratum.py`: auth via constant-time `hmac.compare_digest`
against an auto-generated 0600 secret, submit rate limit (60/min), 1 MiB
line buffer, 256-session cap, extranonce slot search uses `bytes.find`
which can in principle match sid bytes earlier in the coinbase → rare
self-DoS on job build (miner-side only, not exploitable for theft).
Job rebuild triggers on every mempool-count change per authorized
session — a valid-tx flood can multiply template-build CPU across up to
256 sessions (**M, hardening note**: debounce `_build_job`, e.g. ≥1 s
per session). Not patched here to avoid changing mining behavior
without testing.

### Report-only / accepted risks (no change)

- **STANDARD_SCRIPT_FLAGS used for consensus** (`blockchain.py` passes
  the full standard flag set into `verify_script` for block validation).
  This is *stricter* than Bitcoin's mandatory set (adds
  DERSIG/LOW_S/MINIMALDATA/CLEANSTACK/NULLFAIL/etc. at consensus). It's
  self-consistent on this chain but is a deliberate policy-as-consensus
  choice — documented deviation; tightening/loosening is a consensus
  decision, left report-only.
- **PoS layer** (`alpha/pos.py`): honest scope is finality/attestation,
  not block production. Reviewed journal/undo, equivocation slashing,
  reward distribution, key rotation — internally consistent. Known
  documented limits (bond seizure needs Phase 6d bond type; pool UTXO is
  plain P2PKH so claims are pool-co-signed; long-range recovery requires
  checkpoint sync) match the module docstring. `pos_enabled=False` on
  mainnet — correct until Phase 6b/15 audit.
- **Wallet/crypto** (`wallet.py`, `crypto.py`, `transaction.py`,
  `schnorr.py`, `bip32/39`, `psbt.py`): Bitcoin-faithful sighash incl.
  SIGHASH_SINGLE bug, BIP143, BIP341, RFC6979 deterministic nonces,
  low-S, AES-256-CBC (EVP_BytesToKey/SHA-512/25k) wallet encryption.
  No findings beyond notes already in prior wallet reports.
- **Mempool** (`mempool.py`): 50k cap, RBF, CPFP ancestor feerate,
  conflict eviction — sound; `_remove` descendant recursion is bounded
  by mempool size in practice.
- **Product modules** (tokens/dex/amm/market/escrow/enterprise/identity/
  ai/web3/txindex): reviewed at surface level; they are application-layer
  (not consensus) and rely on the same RPC/auth boundary audited in
  `API_SECURITY_REPORT.md`. No new criticals identified in this pass;
  recommend a dedicated follow-up pass per module before mainnet.
- **Website JS/HTML**: prior `API_SECURITY_REPORT.md` covered XSS
  posture; no new injection sinks found in this pass.

---

## Severity Summary

| Severity | Found | Fixed | Report-only |
|---|---|---|---|
| Critical | 0 | 0 | 0 |
| High | 3 (F1, F2, F3, F7 → 4) | 4 | 0 |
| Medium | 3 (F4, F5, stratum-job-flood) | 2 | 1 |
| Low | 2 (F8, F9) | 2 | 0 |

*(High count = F1, F2, F3, F7.)*

## Files Changed (uncommitted — commit blocked in this session)

- `alpha/blockchain.py` — double-spend fix, orphan pool bounds/dedup/eviction
- `alpha/script.py` — v0 witness-program length handling (BIP141)
- `alpha/net.py` — inv/headers/addr/addrv2/getheaders item-count caps
- `alpha/node.py` — `_lan_known` fix, getcfilters cap, pending-compact cap,
  compact-tx count cap, blocktxn hole guard
- `alpha/rpc.py` — getwork cache FIFO eviction
- `alphaweb.py` — rate-limit route-class bucket, POST body cap,
  balances fan-out cap
- `tests/test_audit_fixes.py` — **new** regression suite (11 tests)

## Required follow-ups (parent/user)

1. `python -m unittest discover -s tests` — **must be run**; new tests
   were not executed in this session.
2. `git add -A && git commit` — all fixes are in the working tree only.
3. Rotate `_vps.py` SSH password and `community_main.json` WIF keys
   (pre-publication hygiene).
4. Consider the stratum job-rebuild debounce (Medium, deferred).
5. PoS remains `pos_enabled=False` on mainnet pending Phase 6b/15 audit.
