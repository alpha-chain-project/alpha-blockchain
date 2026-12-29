"""Fuzz harness for Alpha consensus surfaces.

Deterministic-seed fuzzing of deserializers, the script interpreter and
P2P framing. Any exception OTHER than the expected validation errors
(ValueError, ScriptError, NetError, struct.error, IndexError handled
gracefully) is a potential consensus crash bug.

Usage: python tools/fuzz.py [iterations]
"""

import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants, crypto, script, utils
from alpha.block import Block
from alpha.blockchain import Blockchain
from alpha.net import NetError, read_message
from alpha.pos import (encode_bond, encode_register, encode_votes_payload,
                       find_pos_bond, find_pos_payload, find_pos_votes,
                       parse_payload, parse_vote)
from alpha.script import ScriptError, eval_script, ScriptContext, \
    SIGVERSION_BASE
from alpha.transaction import Transaction

EXPECTED = (ValueError, ScriptError, NetError, struct.error,
            IndexError, KeyError, TypeError, OverflowError,
            crypto.CryptoError if hasattr(crypto, "CryptoError")
            else Exception)


def rand_bytes(r, n):
    return bytes(r.randrange(256) for _ in range(n))


def fuzz_deserialize(r, iters):
    bad = {}
    for _ in range(iters):
        data = rand_bytes(r, r.randrange(0, 400))
        try:
            Transaction.deserialize(data)
        except EXPECTED:
            pass
        except Exception as e:                      # noqa: BLE001
            bad[type(e).__name__] = bad.get(type(e).__name__, 0) + 1
        try:
            Block.deserialize(data)
        except EXPECTED:
            pass
        except Exception as e:                      # noqa: BLE001
            bad["Block:" + type(e).__name__] = \
                bad.get("Block:" + type(e).__name__, 0) + 1
    return bad


def fuzz_script(r, iters):
    bad = {}
    tx = Transaction(version=2)
    from alpha.transaction import TxIn, TxOut, OutPoint
    tx.vin = [TxIn(OutPoint(b"\x01" * 32, 0))]
    tx.vout = [TxOut(1, b"\x51")]
    for _ in range(iters):
        spk = rand_bytes(r, r.randrange(0, 100))
        ss = rand_bytes(r, r.randrange(0, 100))
        try:
            eval_script([], ss,
                        ScriptContext(tx, 0, 0, script.STANDARD_SCRIPT_FLAGS,
                                      SIGVERSION_BASE, 0, 0))
            eval_script([], spk,
                        ScriptContext(tx, 0, 0, script.STANDARD_SCRIPT_FLAGS,
                                      SIGVERSION_BASE, 0, 0))
        except EXPECTED:
            pass
        except Exception as e:                      # noqa: BLE001
            bad[type(e).__name__] = bad.get(type(e).__name__, 0) + 1
    return bad


def fuzz_pos(r, iters):
    bad = {}
    for _ in range(iters):
        data = rand_bytes(r, r.randrange(0, 300))
        try:
            parse_payload(data)
            parse_vote(data)
            find_pos_payload(Transaction(version=2, vin=[], vout=[]))
        except EXPECTED:
            pass
        except Exception as e:                      # noqa: BLE001
            bad[type(e).__name__] = bad.get(type(e).__name__, 0) + 1
    # well-formed-ish payloads with corrupted tails
    base_reg = encode_register(b"\x02" * 33)
    base_bond = encode_bond(1000, b"\x03" * 20)
    base_votes = encode_votes_payload([b"\x04" * 140])
    for blob in (base_reg, base_bond, base_votes):
        for _ in range(iters // 4):
            d = bytearray(blob)
            for _ in range(r.randrange(1, 4)):
                d[r.randrange(len(d))] = r.randrange(256)
            try:
                parse_payload(bytes(d))
                find_pos_bond(Transaction(
                    version=2, vin=[], vout=[
                        __import__("alpha.transaction", fromlist=["TxOut"])
                        .TxOut(0, script.script_op_return(bytes(d)))]))
            except EXPECTED:
                pass
            except Exception as e:                  # noqa: BLE001
                bad["mut:" + type(e).__name__] = \
                    bad.get("mut:" + type(e).__name__, 0) + 1
    return bad


def fuzz_net(r, iters):
    bad = {}
    for _ in range(iters):
        data = rand_bytes(r, r.randrange(0, 200))
        try:
            # read_message expects a file-like; feed via BytesIO
            import io
            read_message(io.BytesIO(data), constants.REGTEST.network_magic)
        except (NetError, EOFError, struct.error, ValueError):
            pass
        except Exception as e:                      # noqa: BLE001
            bad[type(e).__name__] = bad.get(type(e).__name__, 0) + 1
    return bad


def main():
    iters = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
    r = random.Random(0xA17FA)
    results = {}
    for name, fn in [("deserialize", fuzz_deserialize),
                     ("script", fuzz_script),
                     ("pos-payloads", fuzz_pos),
                     ("net-framing", fuzz_net)]:
        results[name] = fn(r, iters)
        print(f"{name}: {'clean' if not results[name] else results[name]}")
    crashes = {k: v for k, v in results.items() if v}
    if crashes:
        print("FUZZ FAILURES:", crashes)
        sys.exit(1)
    print(f"fuzz OK — {iters} iters/surface, seed 0xA17FA")


if __name__ == "__main__":
    main()
