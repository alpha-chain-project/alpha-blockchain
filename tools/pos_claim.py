#!/usr/bin/env python3
"""Claim accrued validator rewards (OP_CLAIM) — pool-funded payout.

Builds the claim transaction exactly as the consensus rules require
(alpha/blockchain.py::_check_pos_claims):
  * >=1 input spends a mature validator_pool_spk UTXO (pool funds the
    payout — claims redistribute, never mint)
  * OP_RETURN carries encode_claim() signed by the validator key
  * an output pays >= amount to the claimant's p2pkh/p2wpkh script

Run on the node host (reads the datadir, broadcasts via localhost RPC):

  python tools/pos_claim.py --datadir <datadir> --address <addr> \
      [--amount <alpha>] [--rpcport <port>] [--poolkey <wif-file>]

--amount defaults to the validator's full accrued rewards balance.
The pool key file defaults to ./testnet_pool.key (testnet/regtest demo
key — never use for real funds).
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants, crypto, script
from alpha import rpc as rpcmod
from alpha.blockchain import Blockchain
from alpha.pos import PosDB, encode_claim
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.utils import hash_to_hex
from alpha.wallet import Wallet, WalletKey, wif_decode

COIN = constants.COIN
FEE_SATS = 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--datadir", required=True)
    ap.add_argument("--address", required=True)
    ap.add_argument("--chain", default="regtest",
                    choices=["main", "test", "regtest"])
    ap.add_argument("--amount", type=float, default=None,
                    help="ALPHA to claim (default: all accrued rewards)")
    ap.add_argument("--rpcport", type=int, default=None)
    ap.add_argument("--poolkey", default="testnet_pool.key",
                    help="file containing the pool WIF")
    ap.add_argument("--dry-run", action="store_true",
                    help="build + print tx, do not broadcast")
    args = ap.parse_args()

    params = {"main": constants.MAINNET, "test": constants.TESTNET,
              "regtest": constants.REGTEST}[args.chain]
    pool_spk = getattr(params, "validator_pool_spk", None)
    if pool_spk is None:
        print("error: chain has no validator_pool_spk", file=sys.stderr)
        return 1

    # -- keys ----------------------------------------------------------------
    wallet = Wallet(params, os.path.join(args.datadir, "wallet.json"))
    vkey = wallet._key_for_address(args.address)
    if vkey is None:
        print("error: address not in wallet", file=sys.stderr)
        return 1
    wif = None
    with open(args.poolkey) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                wif = line
                break
    pool_priv, _ = wif_decode(wif, params)
    pool_key = WalletKey(pool_priv, True)
    if pool_key.script_p2pkh != pool_spk:
        print("error: pool key does not match validator_pool_spk",
              file=sys.stderr)
        return 1

    # -- chain state ----------------------------------------------------------
    chain = Blockchain(params, data_dir=os.path.join(args.datadir, "chain"))
    pos = PosDB(params, chain, args.datadir)
    pub = crypto.serialize_pubkey(vkey.pubkey_point, True)
    accrued = pos.rewards.get(pub, 0)
    if accrued <= 0:
        print(f"no accrued rewards for {args.address} (rewards={accrued})")
        return 0

    amount = int(round(args.amount * COIN)) if args.amount is not None \
        else accrued
    amount = min(amount, accrued)
    if amount <= 0:
        print("error: nothing to claim", file=sys.stderr)
        return 1

    # -- pick mature pool UTXOs (a claim may spend several) -------------------
    mature = chain.height - params.coinbase_maturity
    pool_coins = sorted(
        ((k, c) for k, c in chain.utxo.items()
         if c.txout.script_pubkey == pool_spk and c.height <= mature),
        key=lambda kv: -kv[1].txout.value)
    need = amount + FEE_SATS
    chosen, covered = [], 0
    for k, c in pool_coins:
        chosen.append((k, c))
        covered += c.txout.value
        if covered >= need:
            break
    if covered < need:
        print(f"error: pool UTXOs cover {covered / COIN:.4f} ALPHA, "
              f"need {need / COIN:.4f}", file=sys.stderr)
        return 1
    change = covered - amount - FEE_SATS

    # -- build + sign -----------------------------------------------------------
    payload = encode_claim(vkey.priv, params, amount, vkey.pubkey_hash)
    tx = Transaction(version=2,
                     vin=[TxIn(OutPoint(txid, n)) for (txid, n), _ in chosen],
                     vout=[TxOut(0, script.script_op_return(payload)),
                           TxOut(amount, script.script_p2wpkh(
                               vkey.pubkey_hash)),
                           TxOut(change, pool_spk)],
                     locktime=0)
    for i, (_, coin) in enumerate(chosen):
        sighash = tx.signature_hash(pool_spk, i, 1)   # SIGHASH_ALL
        sig = crypto.ecdsa_sign_der(sighash, pool_priv) + b"\x01"
        tx.vin[i].script_sig = (script.push_data(sig)
                                + script.push_data(pool_key.pubkey))

    print(f"claim txid : {hash_to_hex(tx.txid())}")
    print(f"amount     : {amount / COIN} ALPHA -> {args.address}")
    print(f"pool inputs: {len(chosen)} "
          f"({covered / COIN:.4f} ALPHA)")
    print(f"fee        : {FEE_SATS} sats")
    if args.dry_run:
        print("dry-run: not broadcast")
        return 0

    rpcport = args.rpcport or {"main": 8332, "test": 18332,
                               "regtest": 18443}[args.chain]
    auth = rpcmod.get_cookie(args.datadir)
    res = rpcmod.call("127.0.0.1", rpcport, "sendrawtransaction",
                      [tx.serialize().hex()], auth=auth)
    print("broadcast  :", res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
