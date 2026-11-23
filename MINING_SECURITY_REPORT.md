# Mining Security Report — Alpha Blockchain (Phase 1 audit)

Scope: `alpha/miner.py`, `alpha/pool.py`, `alpha/stratum.py`,
`alpha/rpc.py` (getwork/submitwork/getblocktemplate/submitblock/generatetoaddress),
`mine_alpha.py`, `pool_miner.py`, `stratum_miner.py`, and the consensus reward
check in `alpha/blockchain.py`.

**No mining security test report exists yet** — this is a design/implementation
audit, not a test result.

---

## 1. How mining works today

Three paths, all terminating in `Blockchain.add_block` full validation:

1. **Solo RPC mining** — `generatetoaddress`/`generate` → `node.generate_block`
   → `miner.create_block_template` + `mine_block` (in-process grind).
2. **getwork pool** — `getwork(address, pool=True)` returns a template whose
   coinbase pays the **pool payout address**; `submitwork` verifies submitted
   nonces against `pool_target` (shares) and `target` (blocks). On a block,
   `pool.on_block` distributes `reward_sats` pro-rata to recorded shares.
3. **Stratum** — `alpha/stratum.py` JSON-line protocol; server builds
   coinbase paying the **miner directly**; `mining.submit` verified
   server-side; solo (no pooled credit).
4. **GBT** — `getblocktemplate`/`submitblock`: external miner builds own
   coinbase; node fully validates on submit.

## 2. Reward-integrity assessment (the core requirement)

**What is verified (good):**
- Every block — however produced — goes through `add_block` → PoW check,
  merkle/witness-commitment check, full tx validation, and
  `reward ≤ subsidy + fees` enforcement in `_connect_block`. A miner **cannot**
  claim more than subsidy+fees; coinbase outputs are just UTXOs.
- Shares are **hash-verified** (`digest ≤ pool_target`), not self-reported —
  fake shares are impossible by construction.
- `submitwork` dedups nonces per workid (`seen` set) and rejects stale
  templates for credit (blocks on stale → error).
- Stratum `mining.authorize` requires the operator secret; session caps +
  submit rate limit exist.
- Pool payout goes through the node wallet's normal UTXO spend path after
  maturity — same rules as any tx.

**Gaps / risks:**

| ID | Sev | Issue |
|---|---|---|
| MS-1 | H | `submitwork` has **no rate limit and no batch cap** at the RPC layer (alphaweb caps HTTP batches at 500, but RPC accepts arbitrary lists) → Python-loop SHA-256d per nonce = CPU DoS for cookie holders. Fix: rate limit + max batch + optional C-accelerated check. |
| MS-2 | M | Pool share/payout state (`pool.py`) is **in-memory only** — restart loses pending credits; also `_work_cache`/`_work_rl` are class-level dicts shared across RPC instances. Persist shares/payouts to SQLite. |
| MS-3 | M | `generatetoaddress` on mainnet = unlimited synchronous PoW grind per RPC call; no rate limit → node CPU DoS. Restrict or rate-limit; consider regtest-only flag for `generate`. |
| MS-4 | M | `miner.py` extranonce grinding appends a push per cycle → coinbase scriptSig grows unbounded → after ~grinding enough, template produces **invalid blocks** (>100-byte scriptSig). Fix: fixed-size extranonce slot. |
| MS-5 | M | `getblocktemplate` fidelity gaps: no longpoll, `capabilities` lacks `workid`, `mutable` omits `coinbase`, `coinbasevalue`/`subsidy` semantics assume node payout (miner-built coinbase must still be ≤ subsidy+fees — enforced on submit, OK). Document for external-miner authors. |
| MS-6 | L | Stratum: no vardiff (fixed share diff = pool-target/1e6-ish), no per-IP limits beyond session count, jobs rebuilt per notify (template-build CPU per miner connect — moderate). Add vardiff + job caching. |
| MS-7 | L | `pool_target` capped at 2^255 — at very high difficulty the effective share diff silently tightens; verify math at launch diff. |
| MS-8 | L | `mine_alpha.py` measures hashrate client-side only — never used for rewards (correct); ensure UI doesn't imply otherwise. |

## 3. Attack-surface tests still required (Phase 5/13)

- Modified mining client submitting over-reward coinbase → must reject.
- Nonce/ntime/bits manipulation, timestamp edge cases (>2h future, MTP).
- Fake shares (impossible by design — add regression test anyway), duplicate
  share submissions across workids, share-replay after template refresh.
- Block withholding / selfish-mining simulation on regtest (2-node).
- Pool payout fraud: double-credit on restart, payout-address substitution,
  pro-rata rounding exploits (dust-level, verify integer math).
- 51%/difficulty-manipulation scenarios on regtest.
- Reward overflow: coinbase = subsidy+fees exactly vs +1 (must reject).
- GBT/submitblock path: malformed coinbase, missing witness commitment,
  oversized blocks, non-standard-but-consensus txs.

## 4. Verdict

The **consensus reward check is sound** — miners cannot over-claim through any
path because all blocks are fully validated. The weak points are **RPC/DoS
exposure** (MS-1/MS-3), **state durability** (MS-2), and the **extranonce
growth bug** (MS-4) which can silently produce invalid templates. No critical
reward-theft vector found in static review; the above must be fixed and
tested before mainnet.
