#!/usr/bin/env python3
"""Emission schedule simulation for Alpha Blockchain (Phase 2).

Verifies that a candidate subsidy schedule sums to EXACTLY 21,000,000 ALPHA
with integer arithmetic only, and reports era boundaries, block counts and
the truncation point. No floats in the consensus math — everything is in
alphasats (1 ALPHA = 100,000,000 base units).

Usage: python tools/emission_sim.py [--subsidy 10] [--halving 1051200]
"""
import argparse

COIN = 100_000_000
MAX_SUPPLY_SATS = 21_000_000 * COIN


def simulate(subsidy_alpha: int, halving_blocks: int,
             max_halvings: int = 64):
    """Return (eras, total_sats, truncated_era, truncated_blocks).

    Each era pays `subsidy_alpha` ALPHA per block, halving each era.
    The final era is truncated so cumulative issuance == MAX_SUPPLY_SATS.
    All math in alphasats (integers).
    """
    subsidy_sats = subsidy_alpha * COIN
    eras = []
    issued = 0
    height = 0
    truncated_era = None
    truncated_blocks = 0

    for era in range(max_halvings + 1):
        era_subsidy = subsidy_sats >> era          # integer halving
        if era_subsidy == 0:
            break
        remaining = MAX_SUPPLY_SATS - issued
        if remaining <= 0:
            break
        # full era would issue halving_blocks * era_subsidy
        era_capacity = halving_blocks * era_subsidy
        if era_capacity <= remaining:
            blocks = halving_blocks
            era_issued = era_capacity
        else:
            # truncated final era — must divide evenly or we lose dust
            blocks = remaining // era_subsidy
            era_issued = blocks * era_subsidy
            truncated_era = era
            truncated_blocks = blocks
        issued += era_issued
        height += blocks
        eras.append({
            "era": era,
            "start_height": height - blocks,
            "blocks": blocks,
            "subsidy_alpha": era_subsidy / COIN,
            "subsidy_sats": era_subsidy,
            "issued_alpha": era_issued / COIN,
            "cumulative_alpha": issued / COIN,
            "truncated": era == truncated_era,
        })
        if truncated_era is not None:
            break

    # exactness check — dust must be zero
    dust = MAX_SUPPLY_SATS - issued
    exact = (dust == 0 and truncated_era is not None)
    return eras, issued, truncated_era, truncated_blocks, dust, exact, height


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subsidy", type=int, default=10,
                    help="initial subsidy in ALPHA (integer)")
    ap.add_argument("--halving", type=int, default=1_051_200,
                    help="blocks per halving era")
    a = ap.parse_args()

    eras, issued, t_era, t_blocks, dust, exact, height = simulate(
        a.subsidy, a.halving)

    print(f"params: subsidy={a.subsidy} ALPHA/block, halving={a.halving} blocks")
    print(f"final height (issuance complete): {height:,} blocks")
    print(f"issuance duration @120s/block: {height*120/86400/365.25:.1f} years")
    print(f"truncated era: {t_era} after {t_blocks:,} blocks")
    print(f"total issued: {issued/COIN:,.8f} ALPHA")
    print(f"unissued dust: {dust} alphasats ({dust/COIN:.8f} ALPHA)")
    print(f"EXACT 21M CAP: {'YES' if exact else 'NO — DUST REMAINS'}")
    print()
    print(f"{'era':>4} {'start':>12} {'blocks':>10} {'subsidy':>14} "
          f"{'era_issued':>16} {'cumulative':>16}")
    for e in eras:
        mark = " *" if e["truncated"] else ""
        print(f"{e['era']:>4} {e['start_height']:>12,} {e['blocks']:>10,} "
              f"{e['subsidy_alpha']:>14.8f} {e['issued_alpha']:>16,.2f} "
              f"{e['cumulative_alpha']:>16,.2f}{mark}")
    return 0 if exact else 1


if __name__ == "__main__":
    raise SystemExit(main())
