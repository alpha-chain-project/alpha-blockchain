#!/usr/bin/env python3
"""community_setup — create an N-of-M multisig community reserve.

Generates:
  * 5 member wallets (each member keeps their own WIF private key)
  * A 3-of-5 multisig reserve address — NO single member can spend alone,
    any 3 of 5 must sign (trustless community fund)
  * An allocation PLAN file — allocation percentages are an off-chain
    governance decision, NOT a consensus rule. ALPHA issuance is the
    10 ALPHA / 120 s emission schedule with halvings every 1,051,200
    blocks (see EMISSION_SCHEDULE.md); there is no protocol-level
    community reserve.

Usage:  python community_setup.py [--chain main|regtest]
"""
import sys, json, secrets, argparse
sys.path.insert(0, ".")
from alpha import constants
from alpha.wallet import WalletKey, wif_encode, ADDRTYPE_BECH32
from alpha.base58 import b58encode_check
from alpha.utils import hash160
from alpha import script

CHAINS = {"main": constants.MAINNET, "test": constants.TESTNET,
          "regtest": constants.REGTEST}
TOTAL_SUPPLY = 21_000_000
RESERVE_PCT = 25          # off-chain plan only — not a consensus rule
MEMBERS = 5
REQUIRED_SIGS = 3

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--chain", default="main", choices=CHAINS)
    a = p.parse_args()
    params = CHAINS[a.chain]
    N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

    members = []
    for i in range(MEMBERS):
        k = WalletKey(priv=secrets.randbelow(N - 1) + 1)
        members.append({
            "member": i + 1,
            "address": k.address(ADDRTYPE_BECH32, params),
            "pubkey": k.pubkey.hex(),
            "wif": wif_encode(k.priv, params),
        })

    redeem = script.script_multisig(
        REQUIRED_SIGS, [bytes.fromhex(m["pubkey"]) for m in members])
    reserve_addr = b58encode_check(
        bytes([params.base58_script_address]) + hash160(redeem))

    reserve_total = TOTAL_SUPPLY * RESERVE_PCT // 100   # plan figure only
    plan = {
        "network": params.name,
        "total_supply": TOTAL_SUPPLY,
        "reserve_pct": RESERVE_PCT,
        "note": "allocation is an off-chain governance plan, not consensus",
        "reserve_alpha": reserve_total,
        "reserve_address": reserve_addr,
        "reserve_type": f"{REQUIRED_SIGS}-of-{MEMBERS} multisig (P2SH)",
        "redeem_script": redeem.hex(),
        "per_member_equal_share": reserve_total // MEMBERS,
        "members": members,
    }

    out = f"community_{params.name}.json"
    with open(out, "w") as f:
        json.dump(plan, f, indent=2)

    print("=" * 66)
    print(f"  ALPHA COMMUNITY — {MEMBERS} members · {params.name.upper()}")
    print("=" * 66)
    for m in members:
        print(f"\nMember {m['member']}")
        print(f"  Address : {m['address']}")
        print(f"  WIF     : {m['wif']}   <-- MEMBER KEEPS SECRET")
    print(f"""
{'-' * 66}
RESERVE (3-of-5 multisig — any 3 members must approve a spend):
  {reserve_addr}

ALLOCATION PLAN (off-chain governance — NOT enforced by consensus)
  Total supply      : {TOTAL_SUPPLY:>12,} ALPHA
  Community reserve : {reserve_total:>12,} ALPHA  ({RESERVE_PCT}%, held in multisig)
  Remainder         : {TOTAL_SUPPLY - reserve_total:>12,} ALPHA  (emission schedule)
  Per member share  : {reserve_total // MEMBERS:>12,} ALPHA (when distributed)

Saved to {out} — keep it PRIVATE (contains member WIF keys).
{'=' * 66}""")

if __name__ == "__main__":
    main()
