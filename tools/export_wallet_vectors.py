#!/usr/bin/env python3
"""Export Alpha wallet integration test vectors -> docs/wallet_vectors.json.

Covers what third-party wallets (Trust Wallet, hardware vendors, SDKs)
need to interop: address derivation for every supported type/network,
WIF round-trips, message sign/verify pairs, and a fully-signed
transaction hex they can validate byte-for-byte.

Run:  python tools/export_wallet_vectors.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alpha import constants, crypto, script
from alpha.transaction import (
    OutPoint, Transaction, TxIn, TxOut, SIGHASH_ALL)
from alpha.utils import hash_to_hex
from alpha.wallet import (
    Wallet, WalletKey, wif_encode, wif_decode, verify_message)


def _key_vectors():
    out = []
    for priv in (1, 2, 0xC0FFEE, 0xDEADBEEFCAFEBABE % crypto.ORDER_N):
        for net_name, params in (
                ("mainnet", constants.MAINNET),
                ("testnet", constants.TESTNET),
                ("regtest", constants.REGTEST)):
            k = WalletKey(priv, compressed=True)
            k_unc = WalletKey(priv, compressed=False)
            wif_c = wif_encode(priv, params, True)
            wif_u = wif_encode(priv, params, False)
            p_c, _ = wif_decode(wif_c, params)
            p_u, _ = wif_decode(wif_u, params)
            assert p_c == priv and p_u == priv
            out.append({
                "privkey_hex": f"{priv:064x}",
                "network": net_name,
                "compressed": True,
                "wif": wif_c,
                "addresses": {
                    "legacy_p2pkh": k.address("legacy", params),
                    "bech32_p2wpkh": k.address("bech32", params),
                    "bech32m_p2tr": k.address("taproot", params),
                },
            })
            out.append({
                "privkey_hex": f"{priv:064x}",
                "network": net_name,
                "compressed": False,
                "wif": wif_u,
                "addresses": {
                    "legacy_p2pkh": k_unc.address("legacy", params),
                    "bech32_p2wpkh": k_unc.address("bech32", params),
                },
            })
    return out


def _message_vectors():
    out = []
    for i, priv in enumerate((1, 42, 0xBEEF)):
        k = WalletKey(priv, compressed=True)
        for net_name, params in (("mainnet", constants.MAINNET),
                                 ("regtest", constants.REGTEST)):
            addr = k.address("legacy", params)
            for msg in ("hello alpha", f"test message {i}", ""):
                # wallet-level sign + module-level verify (Bitcoin format)
                w = Wallet(params, None)
                w.keys = [k]
                sig = w.sign_message(addr, msg)
                ok = verify_message(addr, sig, msg, params)
                assert ok
                out.append({
                    "network": net_name, "address": addr,
                    "privkey_hex": f"{priv:064x}",
                    "message": msg, "signature_b64": sig,
                })
    return out


def _tx_vector():
    """One fully-signed spend: prevout -> P2WPKH out + change."""
    params = constants.REGTEST
    w = Wallet(params, None)
    k = WalletKey(0x1234567890ABCDEF)
    w.keys = [k]
    src = k.address("bech32", params)
    dst = WalletKey(0x777).address("bech32", params)
    fake_txid = bytes(range(32))
    tx = Transaction(
        version=2,
        vin=[TxIn(prevout=OutPoint(fake_txid, 0))],
        vout=[TxOut(1000, script.script_for_address(dst, params)),
              TxOut(4000, script.script_for_address(src, params))],
        locktime=0)
    # sign input 0 — synthetic prevout of 5000 sats paying to src
    prev_spk = script.script_for_address(src, params)
    w.sign(tx, [prev_spk], [5000], [k])
    return {
        "note": "input spends a synthetic prevout; signature valid "
                "for the given script+privkey",
        "tx_hex": tx.serialize(include_witness=True).hex(),
        "txid": hash_to_hex(tx.txid()),
        "input_script": prev_spk.hex(),
        "output0_address": dst,
        "output1_address": src,
    }


def main():
    doc = {
        "generated_by": "tools/export_wallet_vectors.py",
        "note": "Deterministic known-answer vectors for third-party "
                "wallet integration. sighash = Bitcoin BIP143 for "
                "segwit inputs, legacy sighash otherwise.",
        "key_vectors": _key_vectors(),
        "message_vectors": _message_vectors(),
        "tx_vectors": [_tx_vector()],
        "network_params": {
            "mainnet": {
                "p2p_port": constants.MAINNET.default_port,
                "rpc_port": 8332, "message_start": "f9beb4d9",
                "bech32_hrp": constants.MAINNET.bech32_hrp,
            },
            "testnet": {
                "p2p_port": constants.TESTNET.default_port,
                "rpc_port": 20332, "message_start": None,
                "bech32_hrp": constants.TESTNET.bech32_hrp,
            },
            "regtest": {
                "p2p_port": constants.REGTEST.default_port,
                "rpc_port": None, "message_start": None,
                "bech32_hrp": constants.REGTEST.bech32_hrp,
            },
        },
    }
    out = os.path.join(os.path.dirname(__file__), "..", "docs",
                       "wallet_vectors.json")
    with open(out, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"wrote {out} "
          f"({len(doc['key_vectors'])} key, "
          f"{len(doc['message_vectors'])} message vectors)")


if __name__ == "__main__":
    main()
