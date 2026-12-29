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
    ap.add_argument("--pooladdr", default=None,
                    help="pool address for scantxoutset (with --live-coins)")
    ap.add_argument("--dry-run", action="store_true",
                    help="build + print tx, do not broadcast")
    ap.add_argument("--live-coins", action="store_true",
                    help="take tip height + pool UTXOs from the live node "
                         "RPC instead of the on-disk chain (use when the "
                         "stored chain is behind the running node)")
    ap.add_argument("--chunks", type=int, default=1,
                    help="split the claim into N transactions")
    ap.add_argument("--chunk-amount", type=float, default=None,
                    help="ALPHA per chunk tx (default: all in one)")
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

    # -- pick mature pool UTXOs (a claim may spend several) -------------------
    if args.live_coins:
        # The on-disk chain can lag the running node (blocks.dat skips
        # side-branch records on reload). Take height + UTXOs from RPC.
        rpcport0 = args.rpcport or {"main": 8332, "test": 18332,
                                    "regtest": 18443}[args.chain]
        auth0 = rpcmod.get_cookie(args.datadir)
        tip_live = int(rpcmod.call("127.0.0.1", rpcport0,
                                   "getblockcount", [], auth=auth0))
        pool_addr = args.pooladdr
        if pool_addr is None:
            # derive the legacy P2PKH address of the pool script
            from alpha.base58 import b58encode_check
            from alpha import script as _sc
            _t, _d = _sc.solver(pool_spk)
            pkh = _d[0] if isinstance(_d, (list, tuple)) else None
            if pkh is None:
                pkh = pool_spk[3:23]      # a9 14 <20B> 88 ac
            pool_addr = b58encode_check(
                bytes([params.base58_pubkey_address]) + bytes(pkh))
        scan = rpcmod.call("127.0.0.1", rpcport0, "scantxoutset",
                           ["start", pool_addr], auth=auth0)

        class _O:
            __slots__ = ("value", "script_pubkey", "height")

            def __init__(self, s):
                self.value = int(round(float(s["amount"]) * COIN))
                self.script_pubkey = bytes.fromhex(s["scriptPubKey"])
                self.height = int(s["height"])

        class _C:
            __slots__ = ("txout",)

            def __init__(self, s):
                self.txout = _O(s)

        mature = tip_live - params.coinbase_maturity
        pool_coins = []
        for u in scan.get("unspents", []):
            if bytes.fromhex(u["scriptPubKey"]) != pool_spk:
                continue
            if int(u["height"]) > mature:
                continue
            pool_coins.append(((bytes.fromhex(u["txid"])[::-1],
                                int(u["vout"])), _C(u)))
        pool_coins.sort(key=lambda kv: -kv[1].txout.value)
    else:
        mature = chain.height - params.coinbase_maturity
        pool_coins = sorted(
            ((k, c) for k, c in chain.utxo.items()
             if c.txout.script_pubkey == pool_spk and c.height <= mature),
            key=lambda kv: -kv[1].txout.value)

    # -- chunked claims ---------------------------------------------------------
    # A claim tx is funded by pool UTXOs; when the pool is fragmented into
    # thousands of small outputs, one tx cannot cover a large claim within
    # MAX_TX_WEIGHT. --chunks N --chunk-amount A splits the claim into N
    # transactions of ~A ALPHA each (last one takes the remainder).
    chunks = max(1, int(args.chunks))
    chunk_amt = (int(round(args.chunk_amount * COIN))
                 if args.chunk_amount is not None else None)
    used: set = set()
    remaining = accrued
    if args.amount is not None:
        remaining = min(remaining, int(round(args.amount * COIN)))
    txids = []
    for ci in range(chunks):
        if remaining <= 0:
            break
        amount = min(chunk_amt, remaining) if chunk_amt else remaining
        amount = min(amount, remaining)
        if amount <= 0:
            break

        # -- pick mature pool UTXOs (a claim may spend several) -------------
        avail_coins = [kv for kv in pool_coins if kv[0] not in used]
        need = amount + FEE_SATS
        chosen, covered = [], 0
        for k, c in avail_coins:
            chosen.append((k, c))
            covered += c.txout.value
            if covered >= need:
                break
        if covered < need:
            print(f"error: pool UTXOs cover {covered / COIN:.4f} ALPHA, "
                  f"need {need / COIN:.4f} (chunk {ci + 1})",
                  file=sys.stderr)
            return 1
        change = covered - amount - FEE_SATS

        # -- build + sign -----------------------------------------------------
        payload = encode_claim(vkey.priv, params, amount,
                               vkey.pubkey_hash)
        tx = Transaction(version=2,
                         vin=[TxIn(OutPoint(txid, n))
                              for (txid, n), _ in chosen],
                         vout=[TxOut(0, script.script_op_return(payload)),
                               TxOut(amount, script.script_p2wpkh(
                                   vkey.pubkey_hash))],
                         locktime=0)
        if change > 0:
            tx.vout.append(TxOut(change, pool_spk))
        for i, (_, coin) in enumerate(chosen):
            sighash = tx.signature_hash(pool_spk, i, 1)   # SIGHASH_ALL
            sig = crypto.ecdsa_sign_der(sighash, pool_priv) + b"\x01"
            tx.vin[i].script_sig = (script.push_data(sig)
                                    + script.push_data(pool_key.pubkey))

        print(f"[chunk {ci + 1}/{chunks}] txid : "
              f"{hash_to_hex(tx.txid())}")
        print(f"  amount     : {amount / COIN} ALPHA -> {args.address}")
        print(f"  pool inputs: {len(chosen)} "
              f"({covered / COIN:.4f} ALPHA)  weight: {tx.weight()}")
        print(f"  fee        : {FEE_SATS} sats")
        if tx.weight() > constants.MAX_TX_WEIGHT:
            print("  error: tx exceeds MAX_TX_WEIGHT — reduce "
                  "--chunk-amount", file=sys.stderr)
            return 1
        if args.dry_run:
            print("  dry-run: not broadcast")
        else:
            rpcport = args.rpcport or {"main": 8332, "test": 18332,
                                       "regtest": 18443}[args.chain]
            auth = rpcmod.get_cookie(args.datadir)
            res = rpcmod.call("127.0.0.1", rpcport, "sendrawtransaction",
                              [tx.serialize().hex()], auth=auth)
            print("  broadcast  :", res)
            txids.append(hash_to_hex(tx.txid()))
        used.update(k for k, _ in chosen)
        remaining -= amount
    if args.dry_run:
        return 0
    print(f"done: {len(txids)} claim tx(s) broadcast")
    return 0


if __name__ == "__main__":
    sys.exit(main())
