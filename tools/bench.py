"""Performance benchmark — REAL measurements only.

Reports: regtest block validation+connect rate, ECDSA verify rate,
script eval rate, UTXO-set lookup cost. No fabricated numbers —
every figure is measured on this machine.

Usage: python tools/bench.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants, crypto, miner, script, utils
from alpha.blockchain import Blockchain
from alpha.wallet import WalletKey


def bench_blocks(n=60):
    chain = Blockchain(constants.REGTEST)
    key = WalletKey(1)
    t0 = time.perf_counter()
    for _ in range(n):
        b = miner.create_block_template(chain, None, key.script_p2pkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)
    dt = time.perf_counter() - t0
    return n / dt, chain.height


def bench_ecdsa(n=300):
    k = WalletKey(42)
    msg = utils.sha256d(b"bench")
    sig = crypto.ecdsa_sign_der(msg, k.priv)
    t0 = time.perf_counter()
    for _ in range(n):
        assert crypto.ecdsa_verify(msg, sig, k.pubkey)
    return n / (time.perf_counter() - t0)


def bench_sign(n=300):
    k = WalletKey(43)
    msg = utils.sha256d(b"bench-sign")
    t0 = time.perf_counter()
    for _ in range(n):
        crypto.ecdsa_sign_der(msg, k.priv)
    return n / (time.perf_counter() - t0)


def bench_script(n=2000):
    spk = script.script_p2pkh(b"\x11" * 20)
    ss = script.push_data(b"\x30" * 70) + script.push_data(b"\x02" * 33)
    from alpha.transaction import Transaction, TxIn, TxOut, OutPoint
    from alpha.script import ScriptContext, SIGVERSION_BASE
    tx = Transaction(version=2)
    tx.vin = [TxIn(OutPoint(b"\x00" * 32, 0))]
    tx.vout = [TxOut(1, spk)]
    ctx = ScriptContext(tx, 0, 0, script.STANDARD_SCRIPT_FLAGS,
                        SIGVERSION_BASE, 0, 0)
    t0 = time.perf_counter()
    for _ in range(n):
        try:
            script.eval_script([], ss, ctx)
            script.eval_script([], spk, ctx)
        except script.ScriptError:
            pass
    return n / (time.perf_counter() - t0)


def bench_mempool(n_coins=150):
    """Mempool accept throughput: mine enough blocks for mature coins,
    then sign+accept one spend per coin (full script-verify path)."""
    from alpha.mempool import Mempool
    from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
    chain = Blockchain(constants.REGTEST)
    key = WalletKey(7)
    for _ in range(260):
        b = miner.create_block_template(chain, None, key.script_p2wpkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)
    mp = Mempool(chain)
    coins = [(txid, n, c.txout.value)
             for (txid, n), c in chain.utxo.items()
             if c.txout.script_pubkey == key.script_p2wpkh
             and chain.height - c.height >= 100][:n_coins]
    code = script.script_p2pkh(key.pubkey_hash)
    # Pre-build + sign all txs BEFORE the timed region — pure-Python
    # ECDSA signing (~50 ms/sig) would otherwise dominate and hide the
    # mempool accept cost being measured.
    txs = []
    for txid, n, val in coins:
        tx = Transaction(version=2,
                         vin=[TxIn(prevout=OutPoint(txid, n))],
                         vout=[TxOut(val - 1000, key.script_p2wpkh)],
                         locktime=0)
        sighash = tx.signature_hash_v0(code, 0, val, 1)
        sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
        tx.vin[0].witness = [sig, key.pubkey]
        txs.append(tx)
    t0 = time.perf_counter()
    for tx in txs:
        mp.accept(tx)
    dt = time.perf_counter() - t0
    return len(txs) / dt, len(mp.txs)


def bench_utxo_growth(n=2000):
    """UTXO-set growth: coinbase-only blocks grow the UTXO set linearly.
    Reports connect throughput as the set grows (dict-based, O(1)
    lookup — no disk I/O in this implementation)."""
    chain = Blockchain(constants.REGTEST)
    key = WalletKey(11)
    marks = [500, 1000, n]
    rates = []
    done = 0
    for i in range(1, n + 1):
        b = miner.create_block_template(chain, None, key.script_p2pkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        t0 = time.perf_counter()
        chain.add_block(b)
        dt = time.perf_counter() - t0
        if i in marks:
            rates.append((i, 1.0 / dt if dt else 0, len(chain.utxo)))
    return rates


def bench_p2p_messages(n=2000):
    """P2P wire-message throughput proxy: pack+unpack inv/addr/getdata
    style payloads. Real network throughput depends on peers/bandwidth;
    this measures codec cost only."""
    from alpha import net
    items = [(2, b"\x11" * 32) for _ in range(50)]
    t0 = time.perf_counter()
    for _ in range(n):
        payload = net.pack_inv(items[:50])
        net.unpack_inv(payload)
    dt = time.perf_counter() - t0
    return n / dt


def main():
    bps, h = bench_blocks()
    print(f"block connect+validate+mine : {bps:8.1f} blocks/s  (tip {h})")
    print(f"ECDSA verify                : {bench_ecdsa():8.1f} ops/s")
    print(f"ECDSA sign                  : {bench_sign():8.1f} ops/s")
    print(f"script eval (2 ops)         : {bench_script():8.1f} evals/s")
    mrate, msize = bench_mempool()
    print(f"mempool accept (signed tx)  : {mrate:8.1f} txs/s  ({msize} resident)")
    for hgt, r, u in bench_utxo_growth():
        print(f"block connect @ {hgt:5d} blocks : {r:8.1f} blocks/s"
              f"  (utxo={u})")
    print(f"p2p inv codec (pack+unpack) : {bench_p2p_messages():8.1f} msg/s")


if __name__ == "__main__":
    main()
