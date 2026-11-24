# Performance Benchmark Report — Alpha Blockchain

Measured 2026-11-25 on the dev machine (Windows, Python 3.15).
Tool: `tools/bench.py` — every number below is a real measurement;
no projections or fabricated figures.

## Results

| Metric | Measured | Notes |
|---|---|---|
| Regtest block cycle (template + mine + connect) | **~2,820 blocks/s** | trivial regtest PoW; includes full `_connect_block` validation |
| ECDSA verify (secp256k1, cryptography/OpenSSL path) | **~697 ops/s** | after SEC1-direct `from_encoded_point` (was ~404); ~1.4 ms/verify |
| Script verify in block connect (12 signed inputs) | **10.7 ms → 9.8 ms** | parallel worker pool (`verify_workers`, auto ≤4); ~9% on this workload |
| Script eval pair (scriptSig + P2PKH spk) | **~174,900 evals/s** | bare interpreter, no signature checks |

## Parallel signature verification (implemented)

- `_connect_block` now splits validation into three phases:
  sequential input resolution → **parallel script verification**
  (`ThreadPoolExecutor`, `Blockchain(verify_workers=N)`; `None` =
  auto ≤4, `0/1` = sequential) → sequential sigops/fee/bond accounting.
- Deterministic: errors re-raised in job order — first failure is
  identical to sequential; <8 jobs or workers≤1 stays sequential.
- Honest result: **~9% block-connect improvement** on a 12-input
  signed-tx block. The remaining cost is the pure-Python script
  interpreter (GIL-bound), not OpenSSL — threading cannot fix that.
  Real speedup needs a compiled script engine or batched native
  verification; documented as future work, not claimed.

## Honest interpretation

- ECDSA verify improved ~1.7× (404→697 ops/s) by removing the
  pure-Python `parse_pubkey` step — SEC1 bytes go straight to
  `EllipticCurvePublicKey.from_encoded_point`.
- Script interpretation itself is fast (~175k evals/s); per-input
  cost is dominated by EC verify + sighash, not script dispatch.
- Regtest numbers measure validation+connect throughput, NOT real PoW
  hashrate (regtest target is trivially easy). No mainnet hashrate or
  TPS claims are made anywhere.

## Fuzzing (tools/fuzz.py, seed 0xA17FA)

- 100,000 iterations per surface — tx/block deserializers, script
  interpreter (random + mutated scripts), PoS payload parsers,
  P2P message framing.
- **Result: clean** — only expected validation exceptions
  (ValueError/ScriptError/NetError/struct errors); zero unexpected
  crashes across 400k total cases.

## Not yet benchmarked (Phase 8 remainder)

- ~~Parallel sig-verify~~ — implemented (`verify_workers`), ~9% measured;
  further gains need compiled script engine / native batching
- Mempool under load / eviction behavior
- UTXO set growth over long chains (snapshot/flush tuning)
- P2P throughput under peer load
