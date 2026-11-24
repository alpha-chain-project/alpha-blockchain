# Performance Benchmark Report — Alpha Blockchain

Measured 2026-11-25 on the dev machine (Windows, Python 3.15).
Tool: `tools/bench.py` — every number below is a real measurement;
no projections or fabricated figures.

## Results

| Metric | Measured | Notes |
|---|---|---|
| Regtest block cycle (template + mine + connect) | **~2,820 blocks/s** | trivial regtest PoW; includes full `_connect_block` validation |
| ECDSA verify (secp256k1, cryptography/OpenSSL path) | **~404 ops/s** | per-call Python overhead incl. DER decode + pubkey parse |
| Script eval pair (scriptSig + P2PKH spk) | **~174,900 evals/s** | bare interpreter, no signature checks |

## Honest interpretation

- **ECDSA verify is the bottleneck**: ~2.5 ms/verify means a block
  carrying ~400 signature checks approaches block-interval limits on
  slow CPUs. This is exactly why Phase 8 lists *parallel signature
  verification* — not yet implemented. Mainnet blocks at 120 s spacing
  have huge headroom today, but high-throughput chains will need it.
- Script interpretation itself is fast (~175k evals/s); the cost is
  dominated by EC math, not script dispatch.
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

- Parallel sig-verify (needs worker pool design)
- Mempool under load / eviction behavior
- UTXO set growth over long chains (snapshot/flush tuning)
- P2P throughput under peer load
