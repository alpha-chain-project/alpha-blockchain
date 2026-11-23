# Emission Schedule — Verified Simulation (Phase 2)

**Status:** simulated and verified — NOT yet implemented in consensus.
Script: `tools/emission_sim.py` (integer arithmetic only, alphasats).

## Proposed parameters (from spec)

| Parameter | Value |
|---|---|
| Initial block subsidy | 10 ALPHA |
| Target block time | 120 s |
| Halving interval | 1,051,200 blocks (~4 years) |
| Retarget interval | 720 blocks (proposal) |
| Coinbase maturity | 100 blocks |
| Max supply | **exactly 21,000,000 ALPHA** |
| Reward split (proposal) | 95% miner / 5% validator pool (subsidy); 80/20 (fees) |

## Simulation result — the raw schedule EXCEEDS the cap

Untruncated geometric sum = 10 × 2 × 1,051,200 = **21,024,000 ALPHA** —
24,000 ALPHA **over** the cap. A hard consensus cap is therefore mandatory,
not optional.

## Verified exact-cap schedule (tail truncation)

The final (9th) era is truncated so cumulative issuance equals the cap
exactly — zero dust, integer-exact in alphasats:

| Era | Start height | Blocks | Subsidy (ALPHA) | Era issued | Cumulative |
|---|---|---|---|---|---|
| 0 | 0 | 1,051,200 | 10.00000000 | 10,512,000.00 | 10,512,000.00 |
| 1 | 1,051,200 | 1,051,200 | 5.00000000 | 5,256,000.00 | 15,768,000.00 |
| 2 | 2,102,400 | 1,051,200 | 2.50000000 | 2,628,000.00 | 18,396,000.00 |
| 3 | 3,153,600 | 1,051,200 | 1.25000000 | 1,314,000.00 | 19,710,000.00 |
| 4 | 4,204,800 | 1,051,200 | 0.62500000 | 657,000.00 | 20,367,000.00 |
| 5 | 5,256,000 | 1,051,200 | 0.31250000 | 328,500.00 | 20,695,500.00 |
| 6 | 6,307,200 | 1,051,200 | 0.15625000 | 164,250.00 | 20,859,750.00 |
| 7 | 7,358,400 | 1,051,200 | 0.07812500 | 82,125.00 | 20,941,875.00 |
| 8 | 8,409,600 | 1,051,200 | 0.03906250 | 41,062.50 | 20,982,937.50 |
| 9 | 9,460,800 | **873,600** | 0.01953125 | 17,062.50 | **21,000,000.00** |

- **Issuance completes at height 10,334,400** (~39.3 years at 120 s/block).
- After that height, subsidy = 0; only transaction fees are mined.
- Era-9 truncation: 873,600 blocks × 1,953,125 alphasats = exactly the
  remaining 1,706,250,000,000 alphasats — **zero dust**.

## Consensus rules this implies (Phase 4/7 implementation)

1. `subsidy(height)` returns integer alphasats; era = `height // 1,051,200`;
   if `height ≥ 10,334,400` → 0.
2. In era 9, per-block subsidy still 1,953,125 sats; the *era length* is what
   truncates — equivalently: `subsidy = min(schedule_subsidy, remaining_supply
   // blocks_left_in_era)` is NOT how it works; simplest correct rule:
   precompute `LAST_ISSUANCE_HEIGHT = 10,334,400`; `subsidy = 0` beyond it.
   (Verify: cumulative through height H must never exceed cap — add a
   chain-level assertion on every connect.)
3. Miner/validator split applied **after** subsidy computation:
   `miner_out = subsidy*95//100 + fees*80//100`,
   `validator_pool_out = subsidy*5//100 + fees*20//100` — integer floor,
   remainder rule must be defined (recommend: remainder → miner share, so
   `miner + validator == subsidy + fees` exactly, no dust creation).
4. Fees are transfers, not issuance — they never count against the cap, but
   must be verified ≤ actual fee sum per block (already enforced).

## Still to decide before activation

- Retarget interval 720 vs. Bitcoin-style — simulate difficulty-response
  under hashrate shocks before fixing.
- Whether the 5%/20% validator share goes to a consensus-controlled output
  (recommended) vs. an emissions address.
- Testnet may use different params; keep `params`-driven so mainnet/testnet
  differ cleanly.
- Re-run `emission_sim.py` for any param change; add it as a CI check.
