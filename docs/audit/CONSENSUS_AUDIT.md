# CONSENSUS_AUDIT.md — ALPHA Blockchain

Scope: consensus rules, activation schedules, PoW-v2, difficulty, emission, PoS.
Evidence = code + live chain. Nothing modified.

## 1. Parameters (MAINNET, `alpha/constants.py` — verified)

| Param | Value | Note |
|---|---|---|
| pow_limit_bits | 0x1E0FFFFF | restored post-revert |
| pow_target_spacing | 120 s | current era |
| pow_target_timespan | 86,400 s | retarget window |
| interval | **720 blocks** | 86400/120 |
| retarget clamp | 4× per interval | `POW_MAX_ADJUST` |
| subsidy | 10 ALPHA (10⁹ alphasats) | integer-exact |
| halving_interval | 1,051,200 blocks | |
| last_issuance_height | 10,334,400 | subsidy→0; sum == 21,000,000 exactly |
| coinbase_maturity | 100 blocks | |
| pow_v2_height | 1 | PoW-v2 mandatory from genesis of this chain |
| POW_V2_MIN_VERSION | 0x40000000 | live blocks = 0x60000000 ✅ |
| pos_enabled | True | but see §5 — pool gate not reached |
| pos_pool_activation_height | **210,240** | tip is 204,754 — **NOT YET ACTIVE** |
| pos_require_pq | True | mainnet attestations must be PQ-hybrid |
| network_magic | 0xD9B4BEF9 | distinct per chain (main/test/regtest/private) |

## 2. Height-aware schedules (the critical correctness surface)

Three permanent schedules make every historical era validate:

- **pow_spacing_schedule** `((5274,120),(202118,1))` — retarget spacing per era:
  heights <5274 → 120s rule; 5274–202117 → 1s rule (interval 86,400); ≥202118 → 120s (interval 720). The 5s era never hit a retarget so spacing=1 reproduces it.
- **pow_resets** 5 entries `(height,num,den)`: (5276,24,1) (5733,3,1) (6200,4,1) (202118,1,124) (202120,8,1) — all consumed, **none pending**.
- **pow_limit_schedule** `((6200,0x1E3FFFFC),(202118,0x1E0FFFFF))` — easier limit during fast era, original restored; entries permanent so old blocks still validate.

`next_work_required` + `_pow_limit_at` implement all three height-aware lookups; `check_pow` enforces limit-at-height. Verified: node replays full 204k-chain on every restart without rejection.

## 3. Difficulty — live verification (Phase 2)

- Tip 204,754 · difficulty **25.1989** · bits `1e00a28c`
- Retargets observed: 202,320 (3.87→15.5 ×4 clamp), 203,040 (→30.14), 203,760 (30.14→25.44 = ×0.844)
- Math reproduced exactly: window 203,040–203,759 spanned 102,370s vs 86,400s target → ×(86400/102370)=0.844 → 25.44 ✅ rule-faithful, no manual intervention since 202,120
- Block intervals now ~120–160s settling toward 120s target

## 4. Emission — verified

- Supply 2,047,540 at height 204,754 = 204,754×10 exactly (halving far away at 1,051,200)
- `test_mainnet_total_issuance_exactly_21m` + `test_supply_cap_blocks_excess_issuance` green
- Fee market: mempool minrelayfee 1e-5 ALPHA; blocks currently coinbase-only (nTx=1)

## 5. PoS layer — code complete, activation PENDING

| Item | State |
|---|---|
| pos_enabled | True (master switch) |
| pos_checkpoint_interval | 720 blocks (~24h) |
| pos_min_bond | 100 ALPHA (CLTV stake_spk positions) |
| pos_finality_window | 10,000 blocks |
| pos_unbonding_delay | 100 blocks (short-lock stake doesn't vote) |
| pos_committee_size | 0 = all eligible validators |
| pos_delegator_share_bps | 8000 (80% to delegators, 20% operator) |
| pos_subsidy_share_bps / fee_share_bps | 500 / 2000 |
| validator_pool_spk | P2PKH `76a914e301…88ac` (key in gitignored `mainnet_pool.key`) |
| **pos_pool_activation_height** | **210,240 — ~5,486 blocks AHEAD of tip** |

Mechanics verified in code: OP_RETURN registry/bond/votes/claims/rotate ops; domain-separated ECDSA vote digest (magic‖height‖hash); PQ-hybrid votes required (`pos_require_pq`); 2/3 bonded-weight quorum finalizes checkpoint; `_activate` reorg-guard; equivocation = slash+exclusion; claims pool-funded, reward-capped, destination-bound; key rotation moves weight.

**⚠️ Action item:** before height 210,240, miner template must include pool output and pool spend path must be tested — otherwise blocks post-gate could be rejected or rewards misrouted. Currently `generate_block`/stratum templates must already handle it (code path exists) — needs live dry-run on testnet/staging before gate.

## 6. Scripts & validation

P2PKH, P2WPKH/bech32 `alpha1…`, P2SH-multisig, CLTV stake outputs, OP_RETURN data ops, witness programs, PQ script paths (`pqc.py` hybrid), BIP68 CSV, nLockTime/median-time-past, sigop+weight accounting, PQ sigop weights. Adversarial suite covers: bad PoW, double-spend, immature coinbase, supply-cap overflow, timestamp/MTP, merkle mutation, witness-v0 length, deep chains — all green.

## 7. Consensus verdict

**Correct and conservative.** No pending manual interventions; all historical eras validate; emission exact; PoS is opt-in-by-height and cannot affect blocks before 210,240. Residual risk = the activation gate itself (untested on mainnet) + tiny hashrate (security, not correctness).
