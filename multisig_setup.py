#!/usr/bin/env python3
"""multisig_setup — create an N-of-M multisig address (generic tool).

Generates M member wallets (each keeps their own WIF private key) and one
P2SH multisig address that requires K signatures to spend. No allocation,
reserve percentage or tokenomics is assumed — fund the address with
whatever amount the members decide, entirely off-chain.

ALPHA issuance is the consensus emission schedule (10 ALPHA / 120 s,
halving every 1,051,200 blocks — see EMISSION_SCHEDULE.md); there is no
protocol-level community reserve.

Usage:  python multisig_setup.py [--chain main|regtest]
        [--members 5] [--required 3]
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
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--chain", default="main", choices=CHAINS)
    p.add_argument("--members", type=int, default=5)
    p.add_argument("--required", type=int, default=3)
    a = p.parse_args()
    if not (1 < a.members <= 15 and 1 <= a.required <= a.members):
        p.error("need 1 < members <= 15 and 1 <= required <= members")
    params = CHAINS[a.chain]

    members = []
    for i in range(a.members):
        k = WalletKey(priv=secrets.randbelow(N - 1) + 1)
        members.append({
            "member": i + 1,
            "address": k.address(ADDRTYPE_BECH32, params),
            "pubkey": k.pubkey.hex(),
            "wif": wif_encode(k.priv, params),
        })

    redeem = script.script_multisig(
        a.required, [bytes.fromhex(m["pubkey"]) for m in members])
    multisig_addr = b58encode_check(
        bytes([params.base58_script_address]) + hash160(redeem))

    plan = {
        "network": params.name,
        "multisig_address": multisig_addr,
        "type": f"{a.required}-of-{a.members} multisig (P2SH)",
        "redeem_script": redeem.hex(),
        "members": members,
    }

    out = f"multisig_{params.name}.json"
    with open(out, "w") as f:
        json.dump(plan, f, indent=2)

    print("=" * 66)
    print(f"  ALPHA {a.required}-of-{a.members} MULTISIG — {params.name.upper()}")
    print("=" * 66)
    for m in members:
        print(f"\nMember {m['member']}")
        print(f"  Address : {m['address']}")
        print(f"  WIF     : {m['wif']}   <-- MEMBER KEEPS SECRET")
    print(f"""
{'-' * 66}
MULTISIG ADDRESS (any {a.required} of {a.members} members must sign):
  {multisig_addr}

NOTE: no reserve percentage or allocation is set — fund this address
with whatever amount the members decide, entirely off-chain.
ALPHA issuance follows the consensus emission schedule only.

Saved to {out} — keep it PRIVATE (contains member WIF keys).
{'=' * 66}""")


if __name__ == "__main__":
    main()
