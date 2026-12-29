"""JSON-RPC server -- bitcoind-style interface over HTTP.

`alphad` runs this; `alpha-cli` (or curl) calls it.
"""

import hmac
import json
import os
import threading
import time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import constants, crypto, ai as _ai, amm as _amm, dex as _dex, enterprise as _ent, escrow as _esc, identity as _id, market as _market, merkleproof, pos as _pos, script, staking as _stk, tokens as _tokens, wallet as _wallet, web3 as _w3
from .base58 import b58encode_check
from .block import Block
from .transaction import (
    OutPoint, SIGHASH_ALL, Transaction, TxIn, TxOut)
from .utils import (
    BytesReader, compact_to_target, hash160, hash_to_hex, hex_to_hash, now,
)


class RPCError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def _addr_pkh(address: str, params) -> bytes:
    """Extract the 20-byte pubkey-hash from a P2PKH/bech32 address."""
    from .base58 import b58decode_check
    from .bech32 import decode_segwit_address
    if address.startswith(params.bech32_hrp + "1"):
        ver, prog = decode_segwit_address(params.bech32_hrp, address)
        if ver == 0 and len(prog) == 20:
            return bytes(prog)
        raise ValueError("bech32 address must be v0 P2WPKH for swaps")
    raw = b58decode_check(address)
    if raw[0] == params.base58_pubkey_address and len(raw) == 21:
        return raw[1:]
    raise ValueError("address must be P2PKH or P2WPKH for swaps")


RPC_PARSE_ERROR = -32700
RPC_INVALID_REQUEST = -32600
RPC_METHOD_NOT_FOUND = -32601
RPC_INVALID_PARAMS = -32602
RPC_MISC_ERROR = -1
RPC_INVALID_ADDRESS_OR_KEY = -5
RPC_WALLET_INSUFFICIENT_FUNDS = -6


def coins(amount: int) -> float:
    """alphasats -> ALPHA decimal for JSON output."""
    return float(Decimal(amount) / Decimal(constants.COIN))


def sats(amount) -> int:
    """ALPHA decimal -> alphasats."""
    return int(Decimal(str(amount)) * constants.COIN)


def tx_to_json(tx: Transaction, params, block=None, block_height=None,
               tip_height=None) -> dict:
    def script_json(spk: bytes):
        typ, data = script.solver(spk)
        out = {"asm": script_asm(spk), "hex": spk.hex(), "type": typ}
        addr = script.extract_destination(spk, params)
        if addr:
            out["address"] = addr
        return out

    def script_asm(spk: bytes) -> str:
        try:
            parts = []
            for op in script.parse_script(spk):
                if op.data is not None:
                    parts.append(op.data.hex() if op.data else "0")
                else:
                    parts.append(f"OP_{op.opcode:#x}")
            return " ".join(parts)
        except script.ScriptError:
            return spk.hex()

    d = {
        "txid": tx.txid_hex(),
        "hash": hash_to_hex(tx.wtxid()),
        "version": tx.version,
        "size": tx.total_size(),
        "vsize": tx.vsize(),
        "weight": tx.weight(),
        "locktime": tx.locktime,
        "vin": [],
        "vout": [],
    }
    for i, tin in enumerate(tx.vin):
        vin = {"sequence": tin.sequence}
        if tin.is_coinbase():
            vin["coinbase"] = tin.script_sig.hex()
        else:
            vin["txid"] = hash_to_hex(tin.prevout.txid)
            vin["vout"] = tin.prevout.vout
            vin["scriptSig"] = {"asm": script_asm(tin.script_sig),
                                "hex": tin.script_sig.hex()}
        if tin.witness:
            vin["txinwitness"] = [w.hex() for w in tin.witness]
        d["vin"].append(vin)
    for n, tout in enumerate(tx.vout):
        d["vout"].append({
            "value": coins(tout.value),
            "n": n,
            "scriptPubKey": script_json(tout.script_pubkey),
        })
    if block is not None and tip_height is not None:
        d["confirmations"] = tip_height - block_height + 1
        d["blockhash"] = block.hash_hex() if hasattr(block, "hash_hex") else block
    return d


def block_to_json(block: Block, entry, chain, verbosity: int = 1) -> dict:
    d = {
        "hash": block.hash_hex(),
        "confirmations": chain.height - entry.height + 1,
        "height": entry.height,
        "version": block.header.version,
        "merkleroot": hash_to_hex(block.header.merkle),
        "time": block.header.timestamp,
        "mediantime": entry.median_time_past(),
        "nonce": block.header.nonce,
        "bits": f"{block.header.bits:08x}",
        "difficulty": difficulty(block.header.bits, chain.params),
        "chainwork": f"{entry.chainwork:064x}",
        "nTx": len(block.txs),
        "size": block.total_size(),
        "weight": block.weight(),
        "previousblockhash": (hash_to_hex(block.header.prev_hash)
                              if entry.height else None),
        "tx": [tx.txid_hex() for tx in block.txs],
    }
    if verbosity >= 2:
        d["tx"] = [tx_to_json(tx, chain.params, block, entry.height,
                              chain.height) for tx in block.txs]
    return d


def difficulty(bits: int, params) -> float:
    """Bitcoin difficulty = pow_limit_target / current_target."""
    limit = compact_to_target(params.pow_limit_bits)
    cur = compact_to_target(bits)
    return limit / cur if cur else 0.0


# ---------------------------------------------------------------------------
# RPC method implementations
# ---------------------------------------------------------------------------
# Methods that move keys, mint blocks or reconfigure the node. These are
# disabled entirely when alphad runs with --no-sensitive-rpc (for nodes
# exposed to less-trusted local tooling).
SENSITIVE_METHODS = frozenset({
    "dumpprivkey", "importprivkey", "encryptwallet", "walletpassphrase",
    "walletpassphrasechange", "stop", "setpooladdress", "pruneblockchain",
    "dumpmnemonic", "importmnemonic", "upgradewallet",
    "generatetoaddress", "generate", "poolpayout",
})


class RPCMethods:
    def __init__(self, node):
        self.node = node
        self.sensitive_enabled = True

    # -- chain ------------------------------------------------------------
    def getblockcount(self):
        return self.node.chain.height

    def getbestblockhash(self):
        return hash_to_hex(self.node.chain.best_block_hash())

    def getblockhash(self, height: int):
        e = self.node.chain.get_block_index(int(height))
        if e is None:
            raise RPCError(RPC_INVALID_PARAMS, "block height out of range")
        return hash_to_hex(e.hash)

    def getblock(self, blockhash: str, verbosity: int = 1):
        h = hex_to_hash(blockhash)
        entry = self.node.chain.index.get(h)
        block = self.node.chain.get_block(h)
        if entry is None:
            raise RPCError(RPC_INVALID_PARAMS, "block not found")
        if block is None:
            # header/index known but body pruned — Bitcoin-compatible error
            raise RPCError(RPC_MISC_ERROR,
                           "Block not available (pruned data)")
        return block_to_json(block, entry, self.node.chain, int(verbosity))

    def pruneblockchain(self, height: int | None = None):
        """Enable/disable block-body pruning (Bitcoin `pruneblockchain`).

        `height` = number of recent blocks to KEEP (min 288 like
        Bitcoin); omit/0 to disable pruning entirely."""
        chain = self.node.chain
        if height is None or int(height) <= 0:
            chain.set_prune(None)
            return {"pruned": False, "pruneheight": None}
        keep = max(288, int(height))
        if keep >= chain.height:
            raise RPCError(RPC_INVALID_PARAMS,
                           "keep-blocks must be smaller than chain height")
        pruned = chain.set_prune(keep)
        return {"pruned": True, "pruneheight": chain.prune_height(),
                "blocks_pruned_now": pruned}

    def getblockheader(self, blockhash: str):
        h = hex_to_hash(blockhash)
        entry = self.node.chain.index.get(h)
        if entry is None:
            raise RPCError(RPC_INVALID_PARAMS, "block not found")
        return {
            "hash": hash_to_hex(entry.hash),
            "confirmations": self.node.chain.height - entry.height + 1,
            "height": entry.height,
            "version": entry.header.version,
            "merkleroot": hash_to_hex(entry.header.merkle),
            "time": entry.header.timestamp,
            "mediantime": entry.median_time_past(),
            "nonce": entry.header.nonce,
            "bits": f"{entry.header.bits:08x}",
            "difficulty": difficulty(entry.header.bits, self.node.params),
            "chainwork": f"{entry.chainwork:064x}",
        }

    def getblockchaininfo(self):
        chain = self.node.chain
        return {
            "chain": self.node.params.name,
            "blocks": chain.height,
            "headers": chain.height,
            "bestblockhash": hash_to_hex(chain.best_block_hash()),
            "difficulty": difficulty(chain.tip.header.bits, self.node.params),
            "mediantime": chain.tip.median_time_past(),
            "chainwork": f"{chain.tip.chainwork:064x}",
            "initialblockdownload": False,
            "size_on_disk": sum(len(b.serialize()) for b in chain.blocks.values()),
            "pruned": chain.prune_keep is not None,
            "pruneheight": chain.prune_height(),
            "supply": coins(chain.total_supply()),
        }

    def getdifficulty(self):
        return difficulty(self.node.chain.tip.header.bits, self.node.params)

    def gettxout(self, txid: str, n: int):
        coin = self.node.chain.get_utxo(hex_to_hash(txid), int(n))
        if coin is None:
            return None
        return {
            "bestblock": hash_to_hex(self.node.chain.best_block_hash()),
            "confirmations": self.node.chain.height - coin.height + 1,
            "value": coins(coin.txout.value),
            "scriptPubKey": {
                "hex": coin.txout.script_pubkey.hex(),
                "type": script.solver(coin.txout.script_pubkey)[0],
                "address": script.extract_destination(
                    coin.txout.script_pubkey, self.node.params),
            },
            "coinbase": coin.is_coinbase,
        }

    # -- mempool ------------------------------------------------------------
    def getrawmempool(self):
        with self.node.mempool.lock:
            txs = list(self.node.mempool.txs)
        return [hash_to_hex(t) for t in txs]

    def getmempoolspent(self):
        """Outpoints already spent by unconfirmed transactions."""
        spent = []
        with self.node.mempool.lock:
            entries = list(self.node.mempool.txs.values())
        for entry in entries:
            for tin in entry.tx.vin:
                if tin.is_coinbase():
                    continue
                spent.append(hash_to_hex(tin.prevout.txid) + ":" + str(tin.prevout.vout))
        return spent

    def getmempoolinfo(self):
        with self.node.mempool.lock:
            entries = list(self.node.mempool.txs.values())
        return {
            "size": len(entries),
            "bytes": sum(e.tx.total_size() for e in entries),
            "usage": len(entries),
            "mempoolminfee": 0.00001,
        }

    # -- transactions ---------------------------------------------------------
    def _find_tx(self, txid: bytes):
        entry = self.node.mempool.get(txid)
        if entry:
            return entry.tx, None, None
        for e in self.node.chain.active:
            block = self.node.chain.get_block(e.hash)
            if block is None:
                continue
            for tx in block.txs:
                if tx.txid() == txid:
                    return tx, block, e.height
        return None, None, None

    def getrawtransaction(self, txid: str, verbose: bool = False):
        h = hex_to_hash(txid)
        tx, block, height = self._find_tx(h)
        if tx is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "no such transaction")
        if not verbose:
            return tx.serialize().hex()
        return tx_to_json(tx, self.node.params, block, height,
                          self.node.chain.height)

    def decoderawtransaction(self, hexstr: str):
        try:
            tx = Transaction.deserialize(bytes.fromhex(hexstr))
        except (ValueError, KeyError, IndexError) as e:
            raise RPCError(RPC_INVALID_PARAMS, f"tx decode failed: {e}")
        return tx_to_json(tx, self.node.params)

    def sendrawtransaction(self, hexstr: str):
        try:
            tx = Transaction.deserialize(bytes.fromhex(hexstr))
        except (ValueError, KeyError, IndexError) as e:
            raise RPCError(RPC_INVALID_PARAMS, f"tx decode failed: {e}")
        try:
            self.node.submit_tx(tx)
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        return tx.txid_hex()

    # -- wallet -----------------------------------------------------------------
    def getnewaddress(self, addrtype: str = "bech32"):
        return self.node.wallet.new_address(addrtype)

    def upgradewallet(self):
        """Add BIP84, BIP86 and hybrid ML-DSA addresses from the wallet seed."""
        info = self.node.wallet.ensure_upgrade_keys()
        if not info:
            raise RPCError(RPC_MISC_ERROR, "wallet has no HD seed")
        self.node.wallet.save()
        return info

    def getaddresses(self):
        return self.node.wallet.addresses()

    def getbalance(self, minconf: int = 1):
        return coins(self.node.wallet.balance(self.node.chain, int(minconf)))

    def listunspent(self, minconf: int = 0):
        out = []
        for u in self.node.wallet.list_unspent(self.node.chain, int(minconf)):
            out.append({
                "txid": hash_to_hex(u["txid"]),
                "vout": u["vout"],
                "address": script.extract_destination(
                    u["script"], self.node.params),
                "amount": coins(u["value"]),
                "confirmations": u["confirmations"],
                "spendable": True,
            })
        return out

    def sendmany(self, _dummy, outputs: dict, fee_rate=1):
        outs = []
        for addr, amt in outputs.items():
            try:
                outs.append((addr, sats(amt)))
            except Exception:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                               f"bad output {addr}")
        try:
            tx = self.node.wallet.create_transaction(
                self.node.chain, outs, int(fee_rate))
            self.node.submit_tx(tx)
        except ValueError as e:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, str(e))
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        return tx.txid_hex()

    def createrawtransaction(self, inputs: list, outputs) -> str:
        vin = []
        for i in inputs:
            seq = int(i.get("sequence", 0xFFFFFFFF))
            vin.append(TxIn(prevout=OutPoint(hex_to_hash(i["txid"]),
                                           int(i["vout"])), sequence=seq))
        vout = []
        for addr, amt in (outputs.items() if isinstance(outputs, dict)
                          else []):
            if addr == "data":
                vout.append(TxOut(0, script.script_op_return(
                    bytes.fromhex(amt))))
                continue
            try:
                spk = script.script_for_address(addr, self.node.params)
            except ValueError:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                               f"bad address {addr}")
            vout.append(TxOut(sats(amt), spk))
        tx = Transaction(version=constants.TX_VERSION, vin=vin, vout=vout,
                         locktime=0)
        return tx.serialize().hex()

    def signrawtransactionwithwallet(self, hexstr: str):
        try:
            tx = Transaction.deserialize(bytes.fromhex(hexstr))
        except Exception as e:
            raise RPCError(RPC_INVALID_PARAMS, f"tx decode failed: {e}")
        complete = True
        for i, txin in enumerate(tx.vin):
            coin = self.node.chain.utxo.get(txin.prevout.key())
            if coin is None:
                entry = self.node.mempool.get(txin.prevout.txid)
                if entry and txin.prevout.vout < len(entry.tx.vout):
                    out = entry.tx.vout[txin.prevout.vout]
                    spk, val = out.script_pubkey, out.value
                else:
                    complete = False
                    continue
            else:
                spk, val = coin.txout.script_pubkey, coin.txout.value
            key = self.node.wallet._key_for_script(spk)
            if key is None:
                complete = False
                continue
            try:
                _wallet.Wallet.sign_input(tx, i, spk, val, key)
            except ValueError:
                complete = False
        return {"hex": tx.serialize().hex(), "complete": complete}

    def signrawtransaction(self, hexstr: str):
        return self.signrawtransactionwithwallet(hexstr)

    def getreceivedbyaddress(self, address: str):
        try:
            spk = script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        total = 0
        for e in self.node.chain.active:
            block = self.node.chain.get_block(e.hash)
            for tx in block.txs:
                total += sum(o.value for o in tx.vout
                             if o.script_pubkey == spk)
        return coins(total)

    def listreceivedbyaddress(self, minconf: int = 0):
        received = {}
        confs = {}
        tip = self.node.chain.height
        for e in self.node.chain.active:
            block = self.node.chain.get_block(e.hash)
            for tx in block.txs:
                for o in tx.vout:
                    addr = script.extract_destination(o.script_pubkey,
                                                      self.node.params)
                    if addr is None:
                        continue
                    received[addr] = received.get(addr, 0) + o.value
                    confs[addr] = max(confs.get(addr, 0),
                                      tip - e.height + 1)
        return [{"address": a, "amount": coins(v),
                 "confirmations": confs[a]} for a, v in received.items()]

    def signmessage(self, address: str, message: str):
        try:
            return self.node.wallet.sign_message(address, message)
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))

    def verifymessage(self, address: str, signature: str, message: str):
        return _wallet.verify_message(address, signature, message,
                                      self.node.params)

    def sendtoaddress(self, address: str, amount, fee_rate=1):
        try:
            script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        try:
            txs = self.node.wallet.create_send_transactions(
                self.node.chain, address, sats(amount), int(fee_rate),
                mempool=self.node.mempool)
            for tx in txs:
                self.node.submit_tx(tx)
        except ValueError as e:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, str(e))
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        return txs[0].txid_hex()

    # -- burning + multisig -------------------------------------------------------
    def burnalpha(self, amount, note: str = ""):
        """Provably burn ALPHA: sends coins to an OP_RETURN output, which is
        unspendable by consensus — the same mechanism used on Bitcoin."""
        data = ("ALPHABURN:" + str(note)).encode()
        burn_spk = script.script_op_return(data)
        try:
            tx = self.node.wallet.create_transaction(
                self.node.chain, [(burn_spk, sats(amount))], 1)
            self.node.submit_tx(tx)
        except ValueError as e:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, str(e))
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        return {"txid": tx.txid_hex(), "burned": float(amount),
                "note": str(note)}

    def createmultisig(self, nrequired: int, keys: list):
        """Create a m-of-n P2SH multisig address (bitcoind createmultisig)."""
        pubs = []
        for k in keys:
            pk = crypto.parse_pubkey(bytes.fromhex(k))
            pubs.append(crypto.serialize_pubkey(pk, True))
        n = int(nrequired)
        if n < 1 or n > len(pubs) or len(pubs) > 15:
            raise RPCError(RPC_INVALID_PARAMS,
                           "need 1 <= nrequired <= len(keys) <= 15")
        redeem = script.script_multisig(n, pubs)
        addr = b58encode_check(
            bytes([self.node.params.base58_script_address])
            + hash160(redeem))
        return {"address": addr, "redeemScript": redeem.hex()}

    # -- atomic swaps (HTLC) ---------------------------------------------------
    def createswap(self, amount, claim_address: str, refund_address: str,
                   locktime: int):
        """Initiate an atomic swap: creates an HTLC and funds it.

        claim_address  — counterparty claims with the secret
        refund_address — you get coins back after locktime if unclaimed"""
        from . import atomicswap
        params = self.node.params
        secret, secret_hash = atomicswap.make_secret()
        try:
            claim_pkh = _addr_pkh(claim_address, params)
            refund_pkh = _addr_pkh(refund_address, params)
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))
        redeem = atomicswap.htlc_script(secret_hash, claim_pkh, refund_pkh,
                                        int(locktime))
        htlc_addr = atomicswap.htlc_address(redeem, params)
        txid = self.sendtoaddress(htlc_addr, amount)
        return {
            "contract_address": htlc_addr,
            "redeem_script": redeem.hex(),
            "secret": secret.hex(),
            "secret_hash": secret_hash.hex(),
            "locktime": int(locktime),
            "funding_txid": txid,
            "amount": float(amount),
            "warning": "share secret_hash+redeem with counterparty; "
                       "keep 'secret' until they lock their side",
        }

    def decodeswap(self, redeem_hex: str):
        """Decode a swap contract (redeem script)."""
        from . import atomicswap
        try:
            return atomicswap.decode_htlc(bytes.fromhex(redeem_hex))
        except Exception as e:
            raise RPCError(RPC_INVALID_PARAMS, str(e))

    def redeemswap(self, txid: str, vout: int, value, redeem_hex: str,
                   secret_hex: str, dest_address: str, fee=1000):
        """Claim the contract using the secret (counterparty side)."""
        from . import atomicswap
        key = self.node.wallet._key_for_address(dest_address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "dest_address not in this wallet")
        try:
            tx = atomicswap.build_redeem(
                OutPoint(hex_to_hash(txid), int(vout)), sats(value),
                bytes.fromhex(redeem_hex), bytes.fromhex(secret_hex),
                key, script.script_for_address(dest_address,
                                               self.node.params),
                int(fee))
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        self.node.submit_tx(tx)
        return tx.txid_hex()

    def refundswap(self, txid: str, vout: int, value, redeem_hex: str,
                   dest_address: str, fee=1000):
        """Refund the contract after the locktime has passed."""
        from . import atomicswap
        key = self.node.wallet._key_for_address(dest_address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "dest_address not in this wallet")
        info = atomicswap.decode_htlc(bytes.fromhex(redeem_hex))
        try:
            tx = atomicswap.build_refund(
                OutPoint(hex_to_hash(txid), int(vout)), sats(value),
                bytes.fromhex(redeem_hex), key,
                script.script_for_address(dest_address,
                                          self.node.params),
                info["locktime"], int(fee))
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, str(e))
        self.node.submit_tx(tx)
        return tx.txid_hex()

    # -- wallet encryption (bitcoind encryptwallet/walletpassphrase/walletlock) --
    def encryptwallet(self, passphrase: str):
        w = self.node.wallet
        if w.is_encrypted():
            raise RPCError(RPC_MISC_ERROR, "wallet already encrypted")
        w.encrypt(str(passphrase))
        return "wallet encrypted; Alpha server stopping is not required"

    def walletpassphrase(self, passphrase: str, timeout: int = 60):
        w = self.node.wallet
        if not w.is_encrypted():
            raise RPCError(RPC_MISC_ERROR, "wallet is not encrypted")
        try:
            w.unlock(str(passphrase), int(timeout))
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "the passphrase is incorrect")
        return None

    def walletlock(self):
        self.node.wallet.lock()
        return None

    def walletpassphrasechange(self, old: str, new: str):
        try:
            self.node.wallet.change_passphrase(str(old), str(new))
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))
        return None

    def dumpprivkey(self, address: str):
        try:
            return self.node.wallet.export_wif(address)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "address not in wallet")

    def dumpmnemonic(self):
        """Export the wallet's BIP39 recovery phrase (sensitive)."""
        w = self.node.wallet
        if w.is_encrypted() and w.is_locked():
            raise RPCError(RPC_MISC_ERROR, "wallet is locked")
        m = w.mnemonic()
        if m is None:
            raise RPCError(RPC_MISC_ERROR,
                           "wallet has no mnemonic (not HD-BIP39)")
        return m

    def importmnemonic(self, words: str, passphrase: str = ""):
        """Restore an HD wallet from a BIP39 recovery phrase."""
        w = self.node.wallet
        if w.keys or w.hd_seed is not None:
            raise RPCError(RPC_MISC_ERROR,
                           "wallet already has keys/seed")
        try:
            w.init_hd_mnemonic(words, passphrase)
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))
        return {"hd": True, "mnemonic_words": len(words.split())}

    def importprivkey(self, wif: str):
        try:
            k = self.node.wallet.import_wif(wif)
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))
        return k.address("bech32", self.node.params)

    def getwalletinfo(self):
        w = self.node.wallet
        return {
            "balance": coins(w.balance(self.node.chain)),
            "keypoolsize": len(w.all_key_records()) or len(w.keys),
            "txcount": len(w.list_unspent(self.node.chain)),
            "encrypted": w.is_encrypted(),
            "unlocked_until": w._unlock_until if w.is_encrypted() else 0,
        }

    def validateaddress(self, address: str):
        try:
            spk = script.script_for_address(address, self.node.params)
        except ValueError:
            return {"isvalid": False}
        return {
            "isvalid": True,
            "address": address,
            "scriptPubKey": spk.hex(),
            "isscript": spk[0] == script.OP_HASH160 if spk else False,
            "iswitness": script.witness_program(spk) is not None,
        }

    # -- tokens (ALP protocol) ------------------------------------------------------
    def _wallet_scripts(self):
        out = {}
        for k in self.node.wallet.keys:
            for spk in k.scripts():
                out[spk] = k
        return out

    def _find_token_address(self, token_id: bytes, min_amount: int = 1,
                            issuer_only: bool = False):
        """Find a wallet address holding >= min_amount of the token (or the
        issuer address). Returns (script_pubkey, address)."""
        owned = self._wallet_scripts()
        info = self.node.tokens.registry.get(token_id)
        for (tid, spk), amt in self.node.tokens.balances.items():
            if tid != token_id or spk not in owned or amt < min_amount:
                continue
            if issuer_only and (info is None or spk != info.issuer_script):
                continue
            return spk, script.extract_destination(spk, self.node.params)
        return None, None

    def _submit_token_op(self, payload: bytes, signer_spk: bytes,
                         signer_addr: str, recipient_addr: str | None,
                         value: int = 546):
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, payload, signer_addr, recipient_addr, value)
        self.node.submit_tx(tx)
        return tx

    def _funded_address(self):
        """A wallet address that currently has spendable UTXOs."""
        for u in self.node.wallet.list_unspent(self.node.chain, 1):
            return u["script"], script.extract_destination(
                u["script"], self.node.params)
        return None, None

    def createtoken(self, name: str, decimals: int = 0, supply=0,
                    address: str | None = None):
        """Issue a new ALP token. token_id = the txid of this transaction."""
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        signer_spk = script.script_for_address(address, self.node.params)
        payload = _tokens.encode_issue(str(name), int(decimals), sats(0)
                                       if False else int(Decimal(str(supply))
                                       * (10 ** int(decimals))))
        tx = self._submit_token_op(payload, signer_spk, address, address)
        return {"token_id": tx.txid_hex(), "txid": tx.txid_hex(),
                "address": address}

    def sendtoken(self, token_id: str, address: str, amount,
                  fromaddress: str | None = None):
        tid = hex_to_hash(token_id)
        if tid not in self.node.tokens.registry:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        amt = int(Decimal(str(amount)) * 1)  # raw units
        info = self.node.tokens.registry[tid]
        amt = int(Decimal(str(amount)) * (10 ** info.decimals))
        if fromaddress is None:
            spk, fromaddress = self._find_token_address(tid, amt)
            if spk is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "no wallet address holds enough of this token")
        else:
            spk = script.script_for_address(fromaddress, self.node.params)
        payload = _tokens.encode_send(tid, amt)
        tx = self._submit_token_op(payload, spk, fromaddress, address)
        return tx.txid_hex()

    def minttoken(self, token_id: str, amount, address: str | None = None):
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        amt = int(Decimal(str(amount)) * (10 ** info.decimals))
        spk, signer = self._find_token_address(tid, 1, issuer_only=True)
        if spk is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "issuer address not in wallet")
        payload = _tokens.encode_mint(tid, amt)
        tx = self._submit_token_op(payload, spk, signer, address or signer)
        return tx.txid_hex()

    def burntoken(self, token_id: str, amount, address: str | None = None):
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        amt = int(Decimal(str(amount)) * (10 ** info.decimals))
        if address is None:
            spk, address = self._find_token_address(tid, amt)
        else:
            spk = script.script_for_address(address, self.node.params)
        if spk is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                           "no wallet address holds enough of this token")
        payload = _tokens.encode_burn(tid, amt)
        tx = self._submit_token_op(payload, spk, address, address)
        return tx.txid_hex()

    # -- DEX (on-chain order book) ------------------------------------------------
    def dexsell(self, token_id: str, amount, total_price_alpha,
                address: str | None = None):
        """Place a sell order: escrow `amount` tokens for `total_price_alpha`.
        order_id = txid of this transaction."""
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        raw_amt = int(Decimal(str(amount)) * (10 ** info.decimals))
        raw_price = int(Decimal(str(total_price_alpha)) * 10**8 // raw_amt)
        if raw_amt <= 0 or raw_price <= 0:
            raise RPCError(RPC_INVALID_PARAMS, "bad amount/price")
        if address is None:
            spk, address = self._find_token_address(tid, raw_amt)
            if spk is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "no wallet address holds enough of this token")
        else:
            spk = script.script_for_address(address, self.node.params)
        tx = self._submit_token_op(_dex.encode_sell(tid, raw_amt, raw_price),
                                   spk, address, address)
        return {"order_id": tx.txid_hex(), "amount": float(amount),
                "price_alpha": float(total_price_alpha)}

    def dexfill(self, order_id: str, maxalpha=None):
        """Fill an open order: pays the seller, tokens come to your wallet.
        maxalpha — slippage cap: fill rejected if cost exceeds it."""
        oid = hex_to_hash(order_id)
        order = self.node.dex.orders.get(oid)
        if order is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown/closed order")
        max_cost = (int(Decimal(str(maxalpha)) * 10**8)
                    if maxalpha is not None else 0)
        seller_addr = script.extract_destination(order["seller"],
                                                 self.node.params)
        if seller_addr is None:
            raise RPCError(RPC_INVALID_PARAMS, "order has non-std seller")
        # pick a funded address that isn't the seller's
        buyer_addr = None
        for u in self.node.wallet.list_unspent(self.node.chain, 1):
            a = script.extract_destination(u["script"], self.node.params)
            if a != seller_addr:
                buyer_addr = a
                break
        if buyer_addr is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                           "no funded address other than the seller's")
        need = order["amount"] * order["price"]
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _dex.encode_fill(oid, max_cost),
            buyer_addr, seller_addr, need)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "paid_alpha": need / 1e8}

    def dexswap(self, token_id: str, total_alpha, maxalpha=None):
        """Market buy — fills the cheapest open orders for `token_id`
        until `total_alpha` is spent. Multi-hop fast swap in one call."""
        tid = hex_to_hash(token_id)
        budget = int(Decimal(str(total_alpha)) * 10**8)
        cap = (int(Decimal(str(maxalpha)) * 10**8)
               if maxalpha is not None else None)
        # cheapest matching orders first — fast best-price execution
        orders = sorted(
            (o for o in self.node.dex.orders.values() if o["token_id"] == tid),
            key=lambda o: o["price"])
        fills, spent = [], 0
        for o in orders:
            need = o["amount"] * o["price"]
            if spent + need > budget:
                break
            if cap is not None and need > cap:
                continue
            seller_addr = script.extract_destination(o["seller"],
                                                     self.node.params)
            buyer_addr = None
            for u in self.node.wallet.list_unspent(self.node.chain, 1):
                a = script.extract_destination(u["script"], self.node.params)
                if a != seller_addr:
                    buyer_addr = a
                    break
            if buyer_addr is None:
                break
            tx = self.node.wallet.create_token_op_tx(
                self.node.chain, _dex.encode_fill(o["order_id"], cap or 0),
                buyer_addr, seller_addr, need)
            self.node.submit_tx(tx)
            fills.append(tx.txid_hex())
            spent += need
        if not fills:
            raise RPCError(RPC_INVALID_PARAMS, "no fillable orders for token")
        return {"fills": fills, "spent_alpha": spent / 1e8}

    def dexcancel(self, order_id: str):
        """Cancel your own open order; escrowed tokens return to you."""
        oid = hex_to_hash(order_id)
        order = self.node.dex.orders.get(oid)
        if order is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown/closed order")
        seller_addr = script.extract_destination(order["seller"],
                                                 self.node.params)
        tx = self._submit_token_op(_dex.encode_cancel(oid),
                                   order["seller"], seller_addr, seller_addr)
        return tx.txid_hex()

    def dexorders(self):
        return self.node.dex.list_orders(self.node.params)

    # -- AMM (constant-product liquidity pools) ----------------------------------
    def _amt_units(self, tid, amount):
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        return int(Decimal(str(amount)) * (10 ** info.decimals))

    def ammcreate(self, token_a: str, token_b: str, fee_bps: int = 30):
        """Create a liquidity pool for a token pair. pool_id = txid."""
        ta, tb = sorted((hex_to_hash(token_a), hex_to_hash(token_b)))
        if ta == tb:
            raise RPCError(RPC_INVALID_PARAMS, "need two different tokens")
        _, signer = self._funded_address()
        tx = self._submit_token_op(
            _amm.encode_create(ta, tb, int(fee_bps)), signer, signer, signer)
        return {"pool_id": tx.txid_hex(), "fee_bps": int(fee_bps)}

    def ammadd(self, pool_id: str, amount_a, amount_b, address: str = None):
        """Add liquidity — deposits both tokens, mints LP shares."""
        pid = hex_to_hash(pool_id)
        pool = self.node.amm.pools.get(pid)
        if pool is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown pool")
        ra, rb = self._amt_units(pool["ta"], amount_a), self._amt_units(pool["tb"], amount_b)
        if address is None:
            # need an address holding BOTH tokens — search wallet scripts
            owned = self._wallet_scripts()
            address = None
            for (tid, spk), amt in self.node.tokens.balances.items():
                if tid == pool["ta"] and spk in owned and amt >= ra \
                        and self.node.tokens.balance(pool["tb"], spk) >= rb:
                    address = script.extract_destination(spk, self.node.params)
                    break
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "no wallet address holds enough of both tokens")
        spk = script.script_for_address(address, self.node.params)
        tx = self._submit_token_op(_amm.encode_add(pid, ra, rb), spk, address, address)
        return tx.txid_hex()

    def ammremove(self, pool_id: str, shares: int, address: str = None):
        """Remove liquidity — burns LP shares, returns pro-rata tokens."""
        pid = hex_to_hash(pool_id)
        owned = self._wallet_scripts()
        if address is None:
            address = next((script.extract_destination(s, self.node.params)
                            for (p, s), v in self.node.amm.shares.items()
                            if p == pid and s in owned and v >= int(shares)), None)
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, "no LP shares")
        spk = script.script_for_address(address, self.node.params)
        tx = self._submit_token_op(_amm.encode_remove(pid, int(shares)),
                                   spk, address, address)
        return tx.txid_hex()

    def ammswap(self, pool_id: str, token_in: str, amount_in,
                min_out=0, address: str = None):
        """Swap in one call — constant product, min_out = slippage cap."""
        pid, tin = hex_to_hash(pool_id), hex_to_hash(token_in)
        pool = self.node.amm.pools.get(pid)
        if pool is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown pool")
        tout = pool["tb"] if tin == pool["ta"] else pool["ta"]
        raw_in = self._amt_units(tin, amount_in)
        raw_min = self._amt_units(tout, min_out) if min_out else 0
        if address is None:
            spk, address = self._find_token_address(tin, raw_in)
            if spk is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "no wallet address holds enough of token_in")
        else:
            spk = script.script_for_address(address, self.node.params)
        est = self.node.amm.quote(pool, tin, raw_in)
        tx = self._submit_token_op(
            _amm.encode_swap(pid, tin, raw_in, raw_min), spk, address, address)
        info_out = self.node.tokens.registry.get(tout)
        return {"txid": tx.txid_hex(), "expected_out":
                est / (10 ** info_out.decimals) if info_out else est}

    def ammpools(self):
        return self.node.amm.list_pools(self.node.params, self.node.tokens)

    def ammquote(self, pool_id: str, token_in: str, amount_in):
        """Dry-run a swap — returns expected output (no tx)."""
        pid, tin = hex_to_hash(pool_id), hex_to_hash(token_in)
        pool = self.node.amm.pools.get(pid)
        if pool is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown pool")
        tout = pool["tb"] if tin == pool["ta"] else pool["ta"]
        est = self.node.amm.quote(pool, tin, self._amt_units(tin, amount_in))
        info_out = self.node.tokens.registry.get(tout)
        return {"expected_out": est / (10 ** info_out.decimals)
                if info_out else est, "token_out": tout.hex()}

    # -- market data (DEX fills + AMM swaps -> trades/OHLCV) ---------------------
    def dexmarkets(self):
        """All markets with trade count, volumes and last price."""
        out = []
        for m in self.node.market.markets():
            out.append({
                "market": m["market"],
                "trades": m["trades"],
                "base_volume": m["base_volume"],
                "quote_volume": m["quote_volume"],
                "last_price": m["last_price"],
                "last_ts": m["last_ts"],
            })
        return out

    def dextrades(self, market: str | None = None, limit: int = 100):
        """Newest-first executed trades (DEX fills + AMM swaps)."""
        limit = max(1, min(int(limit), 1000))
        out = []
        for t in self.node.market.iter_trades(market=market, limit=limit):
            out.append({
                "txid": hash_to_hex(t["txid"]),
                "height": t["height"], "ts": t["ts"],
                "source": t["source"], "market": t["market"],
                "base_amount": t["base_amount"],
                "quote_amount": t["quote_amount"],
                **{k: v for k, v in t.items()
                   if k in ("price_alphasats", "buyer", "seller",
                            "trader", "token_in")},
            })
        return out

    def dexohlcv(self, market: str, interval="1h", limit: int = 200):
        """OHLCV candles: interval = 1m/5m/15m/30m/1h/4h/1d or seconds."""
        try:
            secs = _market.interval_seconds(interval)
        except ValueError as e:
            raise RPCError(RPC_INVALID_PARAMS, str(e))
        limit = max(1, min(int(limit), 1000))
        return self.node.market.candles(market, secs, limit)

    # -- Identity (DID + verifiable credentials) --------------------------------
    def registeridentity(self, label: str, address: str = None):
        """Anchor your DID on-chain — did:alpha:<address> gets a label."""
        if address is None:
            _, address = self._funded_address()
        spk = script.script_for_address(address, self.node.params)
        tx = self._submit_token_op(
            _id.encode_register(label), spk, address, address)
        return {"did": "did:alpha:" + address, "txid": tx.txid_hex()}

    def issuecredential(self, subject_address: str, ctype: str,
                        credential_hash: str = "", address: str = None):
        """Issue a verifiable credential to a subject DID (e.g. 'kyc').
        Only the hash is anchored on-chain — privacy-preserving."""
        if address is None:
            _, address = self._funded_address()
        spk = script.script_for_address(address, self.node.params)
        try:
            subj = _addr_pkh(subject_address, self.node.params)
        except ValueError as e:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, str(e))
        ch = bytes.fromhex(credential_hash) if credential_hash else b""
        tx = self._submit_token_op(
            _id.encode_claim(subj, ctype, ch), spk, address, address)
        return {"claim_id": tx.txid_hex(),
                "issuer": "did:alpha:" + address,
                "subject": "did:alpha:" + subject_address}

    def revokecredential(self, claim_id: str):
        """Revoke a credential you issued."""
        cid = hex_to_hash(claim_id)
        c = self.node.identity.claims.get(cid)
        if c is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown claim")
        issuer = script.extract_destination(c["issuer"], self.node.params)
        tx = self._submit_token_op(
            _id.encode_revoke(cid), c["issuer"], issuer, issuer)
        return tx.txid_hex()

    def resolveidentity(self, address: str):
        """Resolve a DID — returns its on-chain document + claims."""
        try:
            spk = script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        return self.node.identity.resolve(spk, self.node.params)

    def updateidentity(self, label: str, doc_hash_hex: str = "",
                       address: str = None):
        """Update your DID profile — label + metadata/document hash."""
        if address is None:
            _, address = self._funded_address()
        spk = script.script_for_address(address, self.node.params)
        dh = bytes.fromhex(doc_hash_hex) if doc_hash_hex else b""
        tx = self._submit_token_op(
            _id.encode_register(label, dh), spk, address, address)
        return {"did": "did:alpha:" + address, "txid": tx.txid_hex()}

    def alphaidchallenge(self, address: str, domain: str,
                         nonce: str = None):
        """Alpha ID sign-in challenge — a canonical message the wallet signs
        to prove DID control to an app (verify with verifymessage)."""
        import secrets as _s
        nonce = nonce or _s.token_hex(8)
        msg = (f"Sign in to {domain} with Alpha ID\n"
               f"Address: {address}\nNonce: {nonce}")
        return {"message": msg, "sign_with": "signmessage",
                "verify_with": "verifymessage"}

    def verifycredential(self, claim_id: str, issuer_address: str = None):
        """Check a credential is real, unrevoked, and (optionally) issued
        by a specific issuer — reusable verification."""
        cid = hex_to_hash(claim_id)
        c = self.node.identity.claims.get(cid)
        if c is None:
            return {"valid": False, "reason": "claim not found"}
        issuer = script.extract_destination(c["issuer"], self.node.params)
        if issuer_address is not None and issuer != issuer_address:
            return {"valid": False, "reason": "issuer mismatch"}
        return {"valid": not c["revoked"], "revoked": c["revoked"],
                "type": c["ctype"], "hash": c["chash"].hex(),
                "issuer": issuer, "height": c["height"]}

    # -- RWA (compliant real-world asset tokens) ---------------------------------
    def createrwatoken(self, name: str, decimals: int = 0, supply=0,
                       kyc_required: bool = False,
                       issuer_can_clawback: bool = False,
                       kyc_issuer_address: str = None,
                       address: str = None):
        """Issue a permissioned RWA token — whitelist KYC recipients and/or
        issuer clawback for securities-style compliance."""
        flags = (_tokens.FLAG_KYC_REQUIRED if kyc_required else 0) | \
                (_tokens.FLAG_CLAWBACK if issuer_can_clawback else 0)
        kip = b""
        if kyc_issuer_address:
            kip = _addr_pkh(kyc_issuer_address, self.node.params)
        if address is None:
            _, address = self._funded_address()
        spk = script.script_for_address(address, self.node.params)
        amt = int(Decimal(str(supply)) * (10 ** int(decimals)))
        payload = _tokens.encode_issue_rwa(name, int(decimals), amt,
                                           flags, kip)
        tx = self._submit_token_op(payload, spk, address, address)
        return {"token_id": tx.txid_hex(), "kyc_required": kyc_required,
                "issuer_can_clawback": issuer_can_clawback}

    def rwaclawback(self, token_id: str, holder_address: str, amount,
                    address: str = None):
        """Compliance seizure — issuer reclaims tokens from a holder.
        Only valid for tokens issued with issuer_can_clawback."""
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None or not (info.flags & _tokens.FLAG_CLAWBACK):
            raise RPCError(RPC_INVALID_PARAMS,
                           "not a clawback-enabled RWA token")
        if address is None:
            issuer = script.extract_destination(info.issuer_script,
                                                self.node.params)
            address = issuer
        spk = script.script_for_address(address, self.node.params)
        raw = int(Decimal(str(amount)) * (10 ** info.decimals))
        tx = self._submit_token_op(
            _tokens.encode_clawback(tid, _addr_pkh(holder_address,
                                    self.node.params), raw),
            spk, address, address)
        return tx.txid_hex()

    def rwaretire(self, token_id: str, amount, beneficiary: str = "",
                  address: str = None):
        """Permanently retire tokens (e.g. carbon credit offset) — public,
        immutable retirement certificate anchored on-chain."""
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        if address is None:
            spk, address = self._find_token_address(tid, 1)
            if spk is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "no wallet address holds the token")
        else:
            spk = script.script_for_address(address, self.node.params)
        raw = int(Decimal(str(amount)) * (10 ** info.decimals))
        tx = self._submit_token_op(
            _tokens.encode_retire(tid, raw, beneficiary), spk, address, address)
        return {"txid": tx.txid_hex(), "beneficiary": beneficiary}

    def rwadistribute(self, token_id: str, alpha_amount):
        """Dividend/rental income — pro-rata ALPHA to all holders."""
        tid = hex_to_hash(token_id)
        holders = self.node.tokens.holders(tid)
        if not holders:
            raise RPCError(RPC_INVALID_PARAMS, "no holders")
        total = sum(holders.values())
        total_sat = int(Decimal(str(alpha_amount)) * 10**8)
        outs, paid = [], 0
        for spk, amt in holders.items():
            share = total_sat * amt // total
            if share > 0:
                addr = script.extract_destination(spk, self.node.params)
                if addr:
                    outs.append((addr, share))
                    paid += share
        if not outs:
            raise RPCError(RPC_INVALID_PARAMS, "nothing distributable")
        outputs = [(script.script_for_address(a, self.node.params), s)
                   for a, s in outs]
        tx = self.node.wallet.create_transaction(self.node.chain, outputs, 1)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "paid_alpha": paid / 1e8,
                "holders_paid": len(outs)}

    def rwabacking(self, token_id: str, asset_class: str, custodian: str,
                   audit_hash_hex: str = "", address: str = None):
        """Anchor physical-backing provenance — issuer records the asset's
        class (real_estate/gold/...), custodian and audit/appraisal hash."""
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        if address is None:
            address = script.extract_destination(info.issuer_script,
                                                 self.node.params)
        spk = script.script_for_address(address, self.node.params)
        ah = bytes.fromhex(audit_hash_hex) if audit_hash_hex else b""
        tx = self._submit_token_op(
            _tokens.encode_assetmeta(tid, asset_class, custodian, ah),
            spk, address, address)
        return tx.txid_hex()

    def retirementcerts(self):
        return [{"txid": c["txid"].hex(), "amount": c["amount"],
                 "beneficiary": c["beneficiary"], "height": c["height"]}
                for c in self.node.tokens.retirements]

    # -- Web3: NFTs, marketplace, domains, games ---------------------------------
    def _op(self, payload, address=None):
        if address is None:
            _, address = self._funded_address()
        spk = script.script_for_address(address, self.node.params)
        return self._submit_token_op(payload, spk, address, address)

    def mintnft(self, name: str, uri: str = "", address: str = None):
        """Mint an NFT — unique on-chain collectible owned by `address`."""
        tx = self._op(_w3.nft_mint(name, uri), address)
        return {"nft_id": tx.txid_hex(), "name": name}

    def transfernft(self, nft_id: str, to_address: str, address: str = None):
        nid = hex_to_hash(nft_id)
        spk = self.node.web3.nfts.get(nid, {}).get("owner")
        if address is None and spk:
            address = script.extract_destination(spk, self.node.params)
        tx = self._op(_w3.nft_transfer(nid), address)
        return tx.txid_hex()

    def burnnft(self, nft_id: str, address: str = None):
        nid = hex_to_hash(nft_id)
        spk = self.node.web3.nfts.get(nid, {}).get("owner")
        if address is None and spk:
            address = script.extract_destination(spk, self.node.params)
        return self._op(_w3.nft_burn(nid), address).txid_hex()

    def listnfts(self):
        return self.node.web3.list_nfts(self.node.params)

    def nftsell(self, nft_id: str, price_alpha, address: str = None):
        """List your NFT on the marketplace for `price_alpha`."""
        nid = hex_to_hash(nft_id)
        spk = self.node.web3.nfts.get(nid, {}).get("owner")
        if address is None and spk:
            address = script.extract_destination(spk, self.node.params)
        sat = int(Decimal(str(price_alpha)) * 10**8)
        tx = self._op(_w3.nft_sell(nid, sat), address)
        return {"order_id": tx.txid_hex(), "price_alpha": sat / 1e8}

    def nftbuy(self, order_id: str):
        """Buy a listed NFT — pays seller, NFT comes to you."""
        oid = hex_to_hash(order_id)
        o = self.node.web3.nft_orders.get(oid)
        if o is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown/closed order")
        seller = script.extract_destination(o["seller"], self.node.params)
        buyer = None
        for u in self.node.wallet.list_unspent(self.node.chain, 1):
            a = script.extract_destination(u["script"], self.node.params)
            if a != seller:
                buyer = a
                break
        if buyer is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, "no funded address")
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _w3.nft_buy(oid), buyer, seller, o["price"])
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "paid_alpha": o["price"] / 1e8}

    def nftorders(self):
        return self.node.web3.list_orders(self.node.params)

    def registerdomain(self, name: str, address: str = None):
        """Register a .alpha-style name — first-come-first-served."""
        tx = self._op(_w3.dom_register(name), address)
        return {"name": name, "txid": tx.txid_hex()}

    def setdomainaddress(self, name: str, address: str = None):
        """Point your domain at an address (resolution target)."""
        return self._op(_w3.dom_setaddr(name), address).txid_hex()

    def transferdomain(self, name: str, address: str = None):
        """Transfer domain ownership to the tx's first output."""
        return self._op(_w3.dom_transfer(name), address).txid_hex()

    def resolvedomain(self, name: str):
        """Resolve a name — owner + target address."""
        return self.node.web3.resolve_domain(name, self.node.params)

    def listdomains(self):
        return self.node.web3.list_domains(self.node.params)

    def gameachieve(self, game: str, achievement: str, address: str = None):
        """Record an in-game achievement on-chain (play-to-earn proofs)."""
        return self._op(_w3.game_achieve(game, achievement), address).txid_hex()

    def gamerecords(self, game: str = None):
        return [{"player": script.extract_destination(r["player"],
                         self.node.params), "game": r["game"],
                 "achievement": r["ach"], "height": r["height"]}
                for r in self.node.web3.game_records
                if game is None or r["game"] == game]

    # -- AI: oracle feeds + agents + M2M receipts ---------------------------------
    def oraclecreate(self, name: str, meta: str = "", address: str = None):
        """Create a data feed — you become its verified publisher."""
        tx = self._op(_ai.feed_reg(name, meta), address)
        return {"feed_id": tx.txid_hex(), "name": name}

    def oraclepublish(self, feed_id: str, value: str, timestamp: int = 0,
                      address: str = None):
        """Publish a data point to YOUR feed — verifiably signed by the
        publisher's key (the verified source)."""
        fid = hex_to_hash(feed_id)
        f = self.node.ai.feeds.get(fid)
        if f is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown feed")
        if address is None:
            address = script.extract_destination(f["pub"], self.node.params)
        return self._op(_ai.feed_pub(fid, str(value), int(timestamp)),
                        address).txid_hex()

    def oraclefeeds(self):
        return self.node.ai.list_feeds(self.node.params)

    def oraclelatest(self, feed_id: str):
        f = self.node.ai.feeds.get(hex_to_hash(feed_id))
        return None if f is None else f.get("latest")

    def oraclehistory(self, feed_id: str):
        fid = hex_to_hash(feed_id)
        return [{"value": p["value"], "ts": p["ts"], "height": p["height"]}
                for p in self.node.ai.datapoints.get(fid, [])]

    def agentregister(self, name: str, endpoint: str = "",
                      address: str = None):
        """Register an AI/machine agent — did:alpha-controlled service."""
        tx = self._op(_ai.agent_reg(name, endpoint), address)
        return {"agent_id": tx.txid_hex(), "name": name}

    def listagents(self):
        return self.node.ai.list_agents(self.node.params)

    def agentreceipt(self, tag: str, address: str = None):
        """Record an M2M payment receipt on-chain — the tx's payment output
        is the payment; the OP_RETURN tag is the invoice/job reference."""
        return self._op(_ai.agent_receipt(tag), address).txid_hex()

    def paymentreceipts(self):
        return self.node.ai.list_receipts(self.node.params)

    # -- Enterprise: supply chain + certificates + business registry -------------
    def registeritem(self, name: str, sku: str = "", address: str = None):
        """Register a product/SKU on-chain → item_id for tracking."""
        tx = self._op(_ent.item_reg(name, sku), address)
        return {"item_id": tx.txid_hex(), "name": name}

    def supplyevent(self, item_id: str, stage: str, location: str = "",
                    note: str = "", address: str = None):
        """Append a shipment event — immutable supply-chain history."""
        iid = hex_to_hash(item_id)
        it = self.node.enterprise.items.get(iid)
        if it is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown item")
        if address is None:
            address = script.extract_destination(it["owner"],
                                                 self.node.params)
        return self._op(_ent.item_event(iid, stage, location, note),
                        address).txid_hex()

    def itemhistory(self, item_id: str):
        """Full event timeline for a product (transparency)."""
        return self.node.enterprise.events.get(hex_to_hash(item_id), [])

    def listitems(self):
        return self.node.enterprise.list_items(self.node.params)

    def issuecertificate(self, hash_hex: str, ctype: str = "document",
                         subject: str = "", address: str = None):
        """Anchor a document/cert hash on-chain — tamper-evident proof."""
        h = bytes.fromhex(hash_hex) if hash_hex else b""
        tx = self._op(_ent.cert_issue(h, ctype, subject), address)
        return {"cert_id": tx.txid_hex(), "hash": h.hex()}

    def verifycertificate(self, hash_hex: str):
        """Verify a document's hash was anchored (tamper-evident)."""
        c = self.node.enterprise.verify_cert(bytes.fromhex(hash_hex))
        if c is None:
            return {"verified": False}
        return {"verified": not c["revoked"], "revoked": c["revoked"],
                "type": c["ctype"], "subject": c["subj"],
                "issuer": script.extract_destination(c["issuer"],
                           self.node.params), "height": c["height"]}

    def revokecertificate(self, cert_id: str):
        cid = hex_to_hash(cert_id)
        c = self.node.enterprise.certs.get(cid)
        if c is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown cert")
        issuer = script.extract_destination(c["issuer"], self.node.params)
        return self._op(_ent.cert_revoke(cid), issuer).txid_hex()

    def listcertificates(self):
        return [{"cert_id": c["id"].hex(), "type": c["ctype"],
                 "subject": c["subj"], "revoked": c["revoked"],
                 "height": c["height"]}
                for c in self.node.enterprise.certs.values()]

    def registerbusiness(self, name: str, regnum: str, jurisdiction: str,
                         metadata_hash: str = "", address: str = None):
        """On-chain corporate registry entry."""
        mh = bytes.fromhex(metadata_hash) if metadata_hash else b""
        tx = self._op(_ent.biz_reg(name, regnum, jurisdiction, mh), address)
        return {"biz_id": tx.txid_hex(), "name": name}

    def updatebusiness(self, biz_id: str, field: str, value: str):
        bid = hex_to_hash(biz_id)
        b = self.node.enterprise.biz.get(bid)
        if b is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown business")
        addr = script.extract_destination(b["owner"], self.node.params)
        return self._op(_ent.biz_update(bid, field, value), addr).txid_hex()

    def listbusinesses(self):
        return self.node.enterprise.list_biz(self.node.params)

    def businessinfo(self, biz_id: str):
        b = self.node.enterprise.biz.get(hex_to_hash(biz_id))
        if b is None:
            return None
        b = dict(b)
        b["biz_id"] = b.pop("id").hex()
        b["owner"] = script.extract_destination(b["owner"], self.node.params)
        return b

    def claimfaucet(self, address: str, amount=10):
        """Faucet — free test coins to an address (testnet/regtest only).
        Sends a small amount from the node's faucet balance."""
        if self.node.params == constants.MAINNET:
            raise RPCError(RPC_INVALID_PARAMS,
                           "faucet only on testnet/regtest — mainnet ALPHA "
                           "must be mined or traded")
        amt = min(float(amount), 100.0)
        return self.sendtoaddress(address, amt)

    # -- Escrow & Lending ----------------------------------------------------------
    def _dep(self, tid, amt):
        spk, addr = self._find_token_address(tid, amt)
        if spk is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                           "no wallet address holds enough tokens")
        return spk, addr

    def escrowopen(self, token_id: str, amount, beneficiary: str,
                   arbiter: str, expiry_blocks: int = 1008,
                   terms: str = "", address: str = None):
        """Lock tokens in a 3-party escrow (depositor/beneficiary/arbiter)."""
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        raw = int(Decimal(str(amount)) * (10 ** info.decimals))
        if address is None:
            spk, address = self._dep(tid, raw)
        else:
            spk = script.script_for_address(address, self.node.params)
        exp = self.node.chain.height + int(expiry_blocks)
        tx = self._submit_token_op(
            _esc.esc_open(tid, raw, _addr_pkh(beneficiary, self.node.params),
                          _addr_pkh(arbiter, self.node.params), exp, terms),
            spk, address, address)
        return {"escrow_id": tx.txid_hex(), "expiry_height": exp}

    def _escact(self, op, escrow_id):
        e = self.node.escrow.escrows.get(hex_to_hash(escrow_id))
        if e is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown escrow")
        addr = script.extract_destination(e["dep"], self.node.params)
        return self._op(_esc.esc_op(op, e["id"]), addr).txid_hex()

    def escrowrelease(self, escrow_id: str):
        """Release escrowed tokens to the beneficiary (depositor or arbiter)."""
        return self._escact(_esc.K_ESC * 0 + 2, escrow_id)

    def escrowdispute(self, escrow_id: str):
        """Flag a dispute — freezes until the arbiter acts."""
        return self._escact(3, escrow_id)

    def escrowclaim(self, escrow_id: str):
        """Beneficiary auto-claims after expiry height."""
        return self._escact(4, escrow_id)

    def escrowrefund(self, escrow_id: str):
        """Arbiter refunds the depositor."""
        return self._escact(5, escrow_id)

    def listescrows(self):
        return self.node.escrow.list_escrows(self.node.params)

    def loanopen(self, collateral_token_id: str, collateral_amount,
                 principal_alpha, interest_bps: int = 500,
                 due_blocks: int = 4032, address: str = None):
        """Offer a loan: escrow collateral tokens; ask for ALPHA principal.
        due_blocks ≈ term length (10min blocks); interest in basis points."""
        ctid = hex_to_hash(collateral_token_id)
        info = self.node.tokens.registry.get(ctid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        camt = int(Decimal(str(collateral_amount)) * (10 ** info.decimals))
        pamt = int(Decimal(str(principal_alpha)) * 10**8)
        if address is None:
            spk, address = self._dep(ctid, camt)
        else:
            spk = script.script_for_address(address, self.node.params)
        due = self.node.chain.height + int(due_blocks)
        tx = self._submit_token_op(
            _esc.lend_open(ctid, camt, _esc.ZERO32, pamt,
                           int(interest_bps), due), spk, address, address)
        return {"loan_id": tx.txid_hex(), "due_height": due}

    def loanfund(self, loan_id: str):
        """Lender funds the loan — pays the borrower the ALPHA principal."""
        l = self.node.escrow.loans.get(hex_to_hash(loan_id))
        if l is None or l["state"] != "offered":
            raise RPCError(RPC_INVALID_PARAMS, "no open loan")
        borrower = script.extract_destination(l["borrower"], self.node.params)
        lender = None
        for u in self.node.wallet.list_unspent(self.node.chain, 1):
            a = script.extract_destination(u["script"], self.node.params)
            if a != borrower:
                lender = a
                break
        if lender is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                           "no funded address other than borrower's")
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _esc.lend_op(2, l["id"]), lender, borrower,
            l["pamt"])
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "paid_alpha": l["pamt"] / 1e8}

    def loanrepay(self, loan_id: str):
        """Borrower repays principal+interest — collateral returns."""
        l = self.node.escrow.loans.get(hex_to_hash(loan_id))
        if l is None or l["state"] != "active":
            raise RPCError(RPC_INVALID_PARAMS, "no active loan")
        lender = script.extract_destination(l["lender"], self.node.params)
        borrower = script.extract_destination(l["borrower"], self.node.params)
        repay = l["pamt"] * (10000 + l["bps"]) // 10000
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _esc.lend_op(3, l["id"]), borrower, lender,
            repay)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "repaid_alpha": repay / 1e8}

    def loanseize(self, loan_id: str):
        """After due height, lender claims the borrower's collateral."""
        l = self.node.escrow.loans.get(hex_to_hash(loan_id))
        if l is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown loan")
        addr = script.extract_destination(l["lender"], self.node.params) \
            if l["lender"] else None
        return self._op(_esc.lend_op(4, l["id"]), addr).txid_hex()

    def listloans(self):
        return self.node.escrow.list_loans(self.node.params)

    def createinvoice(self, amount_alpha, label: str = "",
                      address: str = None):
        """Merchant invoice / payment link — share invoice_id with payer."""
        sat = int(Decimal(str(amount_alpha)) * 10**8)
        addr = address or self._funded_address()[1]
        tx = self._op(_esc.inv_create(sat, label), addr)
        return {"invoice_id": tx.txid_hex(),
                "merchant": addr,
                "uri": self.paymenturi(addr, amount_alpha, label)}

    @staticmethod
    def paymenturi(address: str, amount_alpha, label: str = "",
                   message: str = "", chain: str = "alpha") -> str:
        """BIP21-style payment request URI for wallets/QR codes."""
        from urllib.parse import quote
        uri = f"{chain}:{address}?amount={amount_alpha}"
        if label:
            uri += f"&label={quote(label)}"
        if message:
            uri += f"&message={quote(message)}"
        return uri

    def getinvoice(self, invoice_id: str):
        """Public invoice status — safe for merchant checkout polling."""
        inv = self.node.escrow.get_invoice(hex_to_hash(invoice_id))
        if inv is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown invoice")
        return {
            "invoice_id": invoice_id,
            "amount": inv["amt"] / 1e8,
            "label": inv["label"],
            "paid": inv["paid"],
            "merchant": script.extract_destination(
                inv["merchant"], self.node.params),
            "payer": script.extract_destination(
                inv["payer"], self.node.params) if inv.get("payer") else None,
            "pay_txid": hash_to_hex(inv["pay_txid"])
            if inv.get("pay_txid") else None,
            "height": inv["height"],
            "pay_height": inv.get("pay_height"),
        }

    def payinvoice(self, invoice_id: str):
        """Pay a merchant invoice — sends ALPHA to the merchant."""
        iid = hex_to_hash(invoice_id)
        inv = self.node.escrow.invoices.get(iid)
        if inv is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown invoice")
        merch = script.extract_destination(inv["merchant"], self.node.params)
        payer = None
        for u in self.node.wallet.list_unspent(self.node.chain, 1):
            a = script.extract_destination(u["script"], self.node.params)
            if a != merch:
                payer = a
                break
        if payer is None:
            raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS, "no funded address")
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _esc.inv_pay(iid), payer, merch, inv["amt"])
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "paid_alpha": inv["amt"] / 1e8}

    def listinvoices(self):
        return self.node.escrow.list_invoices(self.node.params)

    def kycstatus(self, address: str):
        """Reusable KYC check — returns all valid 'kyc' claims for a DID,
        with issuers. Apps trust whichever issuers they accept."""
        try:
            pkh = _addr_pkh(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        valid = [c for c in self.node.identity.claims.values()
                 if c["subject"] == pkh and c["ctype"] == "kyc"
                 and not c["revoked"]]
        return {"did": "did:alpha:" + address, "kyc_verified": bool(valid),
                "issuers": [script.extract_destination(c["issuer"],
                            self.node.params) for c in valid],
                "count": len(valid)}

    def listtokens(self):
        return self.node.tokens.list_tokens(self.node.params)

    def gettokeninfo(self, token_id: str):
        d = self.node.tokens.token_info(hex_to_hash(token_id),
                                        self.node.params)
        if d is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        return d

    def gettokenbalance(self, token_id: str, address: str | None = None):
        tid = hex_to_hash(token_id)
        info = self.node.tokens.registry.get(tid)
        if info is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown token")
        if address is not None:
            spk = script.script_for_address(address, self.node.params)
            amt = self.node.tokens.balance(tid, spk)
            return {"address": address, "balance": amt,
                    "display_balance": amt / 10 ** info.decimals}
        return self.node.tokens.balance_json(tid, self.node.params)

    def listtokenbalances(self, address: str | None = None):
        if address is not None:
            spks = [script.script_for_address(address, self.node.params)]
        else:
            spks = list(self._wallet_scripts())
        out = []
        for spk in spks:
            for tid, amt in self.node.tokens.balances_for(spk).items():
                info = self.node.tokens.registry.get(tid)
                out.append({
                    "token_id": hash_to_hex(tid),
                    "name": info.name if info else "?",
                    "address": script.extract_destination(spk,
                                                          self.node.params),
                    "balance": amt,
                    "display_balance": amt / 10 ** (info.decimals if info
                                                    else 0),
                })
        return out

    def gettokenholders(self, token_id: str):
        return self.node.tokens.balance_json(hex_to_hash(token_id),
                                             self.node.params)

    # -- proofs / misc ---------------------------------------------------------------
    def gettxoutproof(self, txids: list, blockhash: str | None = None):
        wanted = {hex_to_hash(t) for t in txids}
        if blockhash:
            block = self.node.chain.get_block(hex_to_hash(blockhash))
        else:
            block = None
            for e in self.node.chain.active:
                b = self.node.chain.get_block(e.hash)
                if b and any(tx.txid() in wanted for tx in b.txs):
                    block = b
                    break
        if block is None:
            raise RPCError(RPC_INVALID_PARAMS, "block not found")
        return merkleproof.txout_proof(block, wanted).hex()

    def verifytxoutproof(self, hexstr: str):
        try:
            matched, root, header = merkleproof.verify_proof(
                bytes.fromhex(hexstr))
        except (ValueError, KeyError, IndexError) as e:
            raise RPCError(RPC_INVALID_PARAMS, f"bad proof: {e}")
        return [hash_to_hex(t) for t in matched]

    def getchaintips(self):
        parents = {e.parent.hash for e in self.node.chain.index.values()
                   if e.parent}
        tips = []
        for h, e in self.node.chain.index.items():
            if h in parents:
                continue
            on_main = (e.height < len(self.node.chain.active)
                       and self.node.chain.active[e.height] is e)
            tips.append({
                "height": e.height,
                "hash": hash_to_hex(h),
                "branchlen": 0 if on_main else e.height - (
                    self.node.chain._find_fork(e).height if e.parent else 0),
                "status": "active" if on_main else "valid-fork",
            })
        return tips

    def getblockstats(self, hash_or_height):
        if isinstance(hash_or_height, str) and len(hash_or_height) == 64:
            entry = self.node.chain.index.get(hex_to_hash(hash_or_height))
        else:
            entry = self.node.chain.get_block_index(int(hash_or_height))
        if entry is None:
            raise RPCError(RPC_INVALID_PARAMS, "block not found")
        block = self.node.chain.get_block(entry.hash)
        fees = 0
        total_out = 0
        for tx in block.txs[1:]:
            in_sum = 0
            for tin in tx.vin:
                c = self.node.chain.utxo.get(tin.prevout.key())
                if c:
                    in_sum += c.txout.value
            if in_sum:
                fees += max(0, in_sum - tx.total_output_value())
            total_out += tx.total_output_value()
        return {
            "height": entry.height,
            "hash": hash_to_hex(entry.hash),
            "blockhash": hash_to_hex(entry.hash),
            "time": entry.header.timestamp,
            "mediantime": entry.median_time_past(),
            "txs": len(block.txs),
            "total_size": block.total_size(),
            "total_weight": block.weight(),
            "subsidy": coins(self.node.chain.subsidy(entry.height)),
            "totalfee": coins(fees),
            "total_out": coins(total_out + block.txs[0].total_output_value()),
        }

    def decodescript(self, hexstr: str):
        spk = bytes.fromhex(hexstr)
        typ, data = script.solver(spk)
        out = {"asm": "", "type": typ}
        addr = script.extract_destination(spk, self.node.params)
        if addr:
            out["address"] = addr
        if typ == script.TX_SCRIPTHASH:
            out["p2sh"] = addr
        wp = script.witness_program(spk)
        if wp:
            out["segwit"] = {"version": wp[0], "program": wp[1].hex(),
                             "address": addr}
        return out

    def uptime(self):
        return int(time.time()) - self.node.start_time

    def getnetworkhashps(self, nblocks: int = 120):
        tip = self.node.chain.tip
        n = min(int(nblocks), tip.height)
        if n <= 0:
            return 0
        first = self.node.chain.get_block_index(tip.height - n)
        work = tip.chainwork - first.chainwork
        timespan = max(1, tip.header.timestamp - first.header.timestamp)
        return work / timespan

    def scantxoutset(self, action: str = "start", addrs=None,
                     limit: int = 0):
        if action != "start":
            return {"success": False}
        wanted = None
        wanted_spks = None
        if addrs:
            if isinstance(addrs, str):
                wanted = {a.strip() for a in addrs.split(",") if a.strip()}
            else:
                wanted = {str(a).strip() for a in addrs if str(a).strip()}
            if not wanted:
                wanted = None
        if wanted is not None:
            # fast path: match on scriptPubKey hex directly — no address
            # decode needed for the ~200k non-matching UTXOs
            wanted_spks = set()
            for a in wanted:
                try:
                    wanted_spks.add(script.script_for_address(
                        a, self.node.params).hex())
                except Exception:
                    pass
            if not wanted_spks:
                wanted = wanted_spks = None
        unspents = []
        total = 0
        matched = 0
        # scriptPubKey -> address is deterministic; cache it so repeat
        # scans don't re-decode scripts. Held on the node so all RPC
        # connections share it.
        cache = getattr(self.node, "_spk_addr_cache", None)
        if cache is None:
            cache = self.node._spk_addr_cache = {}
        # Address queries use the script index so a wallet load does not
        # walk every UTXO. Unfiltered dumps still copy the full set.
        with self.node.chain.lock:
            if wanted_spks is not None:
                spk_bytes = [bytes.fromhex(h) for h in wanted_spks]
                items = self.node.chain.utxos_for_scripts(spk_bytes)
            else:
                items = list(self.node.chain.utxo.items())
        for (txid, n), c in items:
            spk = c.txout.script_pubkey.hex()
            if wanted_spks is not None and spk not in wanted_spks:
                continue
            addr = cache.get(spk)
            if addr is None:
                addr = script.extract_destination(c.txout.script_pubkey,
                                                  self.node.params)
                cache[spk] = addr
            if wanted is not None and addr not in wanted:
                continue
            matched += 1
            total += c.txout.value
            if limit and len(unspents) >= limit:
                continue
            unspents.append({
                "txid": hash_to_hex(txid), "vout": n,
                "amount": coins(c.txout.value),
                "height": c.height,
                "coinbase": c.is_coinbase,
                "scriptPubKey": spk,
                "address": addr,
            })
        # Unlocked miner-lock coins stay on the lock script, so an address
        # scan must include them once the unlock height has passed.
        # Still-locked coins stay out of this spendable list.
        if wanted is not None:
            from . import minerlock
            owners = {}
            for addr in wanted:
                try:
                    owner = minerlock.owner_from_payout_script(
                        script.script_for_address(addr, self.node.params))
                except Exception:
                    owner = None
                if owner is not None:
                    owners[owner] = addr
            tip = self.node.chain.height
            seen = {(u["txid"], u["vout"]) for u in unspents}
            with self.node.chain.lock:
                if self.node.chain.utxo and not self.node.chain.utxo_by_spk:
                    self.node.chain._rebuild_utxo_index()
                lock_items = []
                for spk in list(self.node.chain.utxo_by_spk.keys()):
                    parsed = minerlock.parse_lock_spk(spk)
                    if parsed is None or tip < parsed[0]:
                        continue
                    addr = owners.get(parsed[1])
                    if addr is None:
                        continue
                    for key in self.node.chain.utxo_by_spk.get(spk, ()):
                        coin = self.node.chain.utxo.get(key)
                        if coin is not None:
                            lock_items.append((key, coin, addr, spk.hex()))
            for (txid, n), coin, addr, spk in lock_items:
                txid_hex = hash_to_hex(txid)
                if (txid_hex, n) in seen:
                    continue
                matched += 1
                total += coin.txout.value
                if limit and len(unspents) >= limit:
                    continue
                unspents.append({
                    "txid": txid_hex, "vout": n,
                    "amount": coins(coin.txout.value),
                    "height": coin.height,
                    "coinbase": coin.is_coinbase,
                    "scriptPubKey": spk,
                    "address": addr,
                    "unlock_height": minerlock.parse_lock_spk(bytes.fromhex(spk))[0],
                })
        return {"success": True, "unspents": unspents,
                "matched": matched,
                "total_amount": coins(total)}

    def scanlocked(self, addrs=None):
        """Locked mining coins for these addresses, grouped by unlock height.

        Read-only. Does not change balances, spends, or chain data.
        """
        from . import minerlock
        wanted = set()
        if isinstance(addrs, str):
            raw = [a.strip() for a in addrs.split(",") if a.strip()]
        else:
            raw = [str(a).strip() for a in (addrs or []) if str(a).strip()]
        pkhs = {}
        for addr in raw[:100]:
            try:
                owner = minerlock.owner_from_payout_script(
                    script.script_for_address(addr, self.node.params))
            except Exception:
                owner = None
            if owner is not None:
                pkhs[owner] = addr
        tip = self.node.chain.height
        spacing = int(getattr(self.node.params, "pow_target_spacing", 120) or 120)
        lock_n = minerlock.lock_blocks(self.node.params)
        batches = {}
        locked_sats = 0
        if pkhs:
            with self.node.chain.lock:
                if self.node.chain.utxo and not self.node.chain.utxo_by_spk:
                    self.node.chain._rebuild_utxo_index()
                scripts = list(self.node.chain.utxo_by_spk.keys())
                coins_by_spk = []
                for spk in scripts:
                    parsed = minerlock.parse_lock_spk(spk)
                    if parsed is None or parsed[1] not in pkhs:
                        continue
                    if tip >= parsed[0]:
                        continue
                    for key in self.node.chain.utxo_by_spk.get(spk, ()):
                        coin = self.node.chain.utxo.get(key)
                        if coin is not None:
                            coins_by_spk.append((parsed[0], coin.txout.value))
            for unlock, value in coins_by_spk:
                batch = batches.setdefault(unlock, {"unlock_height": unlock,
                                                    "amount_sats": 0,
                                                    "outputs": 0})
                batch["amount_sats"] += value
                batch["outputs"] += 1
                locked_sats += value
        out_batches = []
        for unlock in sorted(batches):
            batch = batches[unlock]
            left = max(0, unlock - tip)
            out_batches.append({
                "unlock_height": unlock,
                "blocks_remaining": left,
                "seconds_remaining": left * spacing,
                "amount": coins(batch["amount_sats"]),
                "outputs": batch["outputs"],
            })
        return {
            "height": tip,
            "lock_blocks": lock_n,
            "spacing": spacing,
            "period": "6-month locking period",
            "locked_amount": coins(locked_sats),
            "batches": out_batches,
        }

    def addresshistory(self, addr: str, limit: int = 100):
        limit = max(1, min(int(limit or 100), 2000))
        return {"address": addr,
                "transactions": self.node.txindex.history(addr, limit)}

    def getmempoolentry(self, txid: str):
        e = self.node.mempool.get(hex_to_hash(txid))
        if e is None:
            raise RPCError(RPC_INVALID_PARAMS, "tx not in mempool")
        return {"size": e.tx.total_size(), "vsize": e.tx.vsize(),
                "weight": e.tx.weight(), "fee": coins(e.fee),
                "time": e.time, "feerate": e.fee_rate}

    def listtransactions(self, count: int = 10):
        owned = set(self._wallet_scripts())
        out = []
        tip = self.node.chain.height
        for e in reversed(self.node.chain.active):
            block = self.node.chain.get_block(e.hash)
            if block is None:
                continue
            for tx in block.txs:
                got = sum(o.value for o in tx.vout
                          if o.script_pubkey in owned)
                if got:
                    out.append({
                        "txid": tx.txid_hex(), "category": "receive",
                        "amount": coins(got),
                        "confirmations": tip - e.height + 1,
                        "blockhash": block.hash_hex(),
                        "blockheight": e.height,
                    })
                if len(out) >= int(count):
                    return out
        return out

    def sendopreturn(self, data_hex: str, address: str | None = None):
        """Embed arbitrary data in the chain via OP_RETURN."""
        if address is None:
            address = self.node.wallet.new_address("bech32")
        spk = script.script_for_address(address, self.node.params)
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, bytes.fromhex(data_hex), address, address)
        self.node.submit_tx(tx)
        return tx.txid_hex()

    # -- staking (CLTV lock-and-earn — yield layer, not consensus) ------------------
    def stakeopen(self, amount, blocks: int = 4320,
                  address: str | None = None):
        """Lock ALPHA in a CLTV output for `blocks` (~30d default at 10min).

        The coins become unspendable by anyone — including the owner —
        until `unlock_height`. Returns the stake_id (the lock txid).
        """
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        value = sats(amount)
        if value <= 0:
            raise RPCError(RPC_INVALID_PARAMS, "amount must be positive")
        blocks = int(blocks)
        if blocks < 1 or blocks > 525600:
            raise RPCError(RPC_INVALID_PARAMS, "blocks out of range")
        unlock = self.node.chain.height + blocks
        pkh = _addr_pkh(address, self.node.params)
        payload = _stk.encode_stake(unlock, pkh)
        signer_spk = script.script_for_address(address, self.node.params)
        tx = self.node.wallet.create_transaction(
            self.node.chain,
            [(_stk.stake_spk(unlock, pkh), value),
             (script.script_op_return(payload), 0)],
            first_input_script=signer_spk)
        self.node.submit_tx(tx)
        return {"stake_id": tx.txid_hex(), "amount_alpha": value / 1e8,
                "unlock_height": unlock, "address": address}

    def _stake(self, stake_id: str):
        st = self.node.staking.stakes.get((hex_to_hash(stake_id), 0))
        if st is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown stake")
        return st

    def unstake(self, stake_id: str):
        """Spend a matured locked output back to the wallet."""
        st = self._stake(stake_id)
        tip = self.node.chain.height
        if not st["open"]:
            raise RPCError(RPC_INVALID_PARAMS, "stake already closed")
        if tip < st["unlock"]:
            raise RPCError(RPC_INVALID_PARAMS,
                           f"locked until height {st['unlock']} "
                           f"(tip {tip})")
        spk = _stk.stake_spk(st["unlock"], st["pkh"])
        addr = script.extract_destination(
            script.script_p2pkh(st["pkh"]), self.node.params)
        key = self.node.wallet._key_for_address(addr)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "stake owner key not in wallet")
        fee = 2000
        if st["amount"] <= fee:
            raise RPCError(RPC_INVALID_PARAMS, "stake too small to spend")
        dest = self.node.wallet.new_address("bech32")
        tx = Transaction(
            version=2,
            vin=[TxIn(OutPoint(hex_to_hash(stake_id), 0))],
            vout=[TxOut(st["amount"] - fee,
                        script.script_for_address(dest, self.node.params))],
            locktime=st["unlock"])
        tx.vin[0].sequence = 0xFFFFFFFE
        sighash = tx.signature_hash(spk, 0, SIGHASH_ALL)
        sig = crypto.ecdsa_sign_der(sighash, key.priv) + b"\x01"
        tx.vin[0].script_sig = (script.push_data(sig)
                                + script.push_data(key.pubkey))
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "to": dest,
                "amount_alpha": (st["amount"] - fee) / 1e8}

    def liststakes(self):
        """All indexed stake positions (locked and closed)."""
        return self.node.staking.listing()

    def stakeinfo(self):
        """Aggregate staking stats."""
        return self.node.staking.stats(self.node.chain.height)

    def stakedistribute(self, amount, address: str | None = None):
        """Pay `amount` ALPHA to open stakers pro-rata on locked size."""
        open_ = [s for s in self.node.staking.stakes.values() if s["open"]]
        if not open_:
            raise RPCError(RPC_INVALID_PARAMS, "no open stakes")
        total = sum(s["amount"] for s in open_)
        pool = sats(amount)
        if pool <= 0:
            raise RPCError(RPC_INVALID_PARAMS, "amount must be positive")
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        outs = {}
        for s in open_:
            a = script.extract_destination(
                script.script_p2pkh(s["pkh"]), self.node.params)
            outs[a] = outs.get(a, 0) + pool * s["amount"] // total
        rem = pool - sum(outs.values())
        if rem:
            outs[next(iter(outs))] += rem
        tx = self.node.wallet.create_transaction(
            self.node.chain,
            [(script.script_for_address(a, self.node.params), v)
             for a, v in outs.items() if v > 0],
            first_input_script=script.script_for_address(
                address, self.node.params))
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "distributed_sats": pool,
                "stakers": len(outs)}

    # -- PoS validator finality (alpha/pos.py) -------------------------------------
    def posinfo(self):
        """PoS finality layer status: validators, bond, quorum, checkpoints."""
        return self.node.pos.status()

    def posvalidators(self):
        """Registered validators with bond weight and slash status."""
        return self.node.pos.validators_listing()

    def posvotes(self, height=None):
        """Recorded attestations, optionally filtered to one height."""
        h = int(height) if height is not None else None
        return self.node.pos.votes_for(h)

    def posfinality(self):
        """Finalized checkpoints: {height: blockhash-hex} + count."""
        pos = self.node.pos
        return {"finalized": {str(h): hash_to_hex(bh)
                              for h, bh in sorted(pos.finalized.items())},
                "count": len(pos.finalized),
                "tip_height": pos.chain.height}

    def posevidence(self, vote_hex: str):
        """Submit equivocation evidence: a serialized attestation that
        conflicts with one already recorded. Slashable offense."""
        try:
            raw = bytes.fromhex(vote_hex)
        except ValueError:
            raise RPCError(RPC_INVALID_PARAMS, "bad hex")
        return self.node.pos.add_vote(raw)

    def posregister(self, address: str | None = None):
        """Register a validator pubkey on-chain (OP_RETURN 'POS' payload).
        Bond is separate: the validator must also hold open STK stake
        positions owned by hash160(this pubkey)."""
        if not self.node.pos.enabled:
            raise RPCError(RPC_INVALID_PARAMS, "pos not enabled on this network")
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        key = self.node.wallet._key_for_address(address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "address not in wallet")
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, _pos.encode_register(pub), address, address)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "pubkey": pub.hex(),
                "address": address}

    def posregisterpq(self, address: str | None = None):
        """Bind an ML-DSA-65 key to a registered validator (OP_REGISTER_PQ).

        Generates a fresh PQ keypair in the wallet (or reuses nothing —
        each call binds a NEW key; call again to rotate). The validator
        pubkey must already be registered (posregister) and the tx must
        confirm before PQ attestations are accepted.
        """
        if not self.node.pos.enabled:
            raise RPCError(RPC_INVALID_PARAMS, "pos not enabled on this network")
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        key = self.node.wallet._key_for_address(address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "address not in wallet")
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        if self.node.pos.validators.get(pub) is None:
            raise RPCError(RPC_INVALID_PARAMS,
                           "pubkey not registered — run posregister first")
        pqpk, _pqsk = self.node.wallet.new_pq_key()
        payload = _pos.encode_register_pq(pub, pqpk)
        tx = self.node.wallet.create_token_op_tx(
            self.node.chain, payload, address, address)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "pubkey": pub.hex(),
                "pq_pubkey": pqpk.hex(), "address": address,
                "note": "PQ binding active after 1 confirmation"}

    def posvote(self, height, blockhash: str, address: str):
        """Sign and submit a checkpoint attestation with a wallet key.
        `address` must control the registered validator pubkey."""
        pos = self.node.pos
        if not pos.enabled:
            raise RPCError(RPC_INVALID_PARAMS, "pos not enabled on this network")
        key = self.node.wallet._key_for_address(address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "address not in wallet")
        try:
            bh = hex_to_hash(blockhash)
        except Exception:
            raise RPCError(RPC_INVALID_PARAMS, "bad blockhash")
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        v = pos.validators.get(pub)
        if v is None:
            raise RPCError(RPC_INVALID_PARAMS,
                           "pubkey not registered — run posregister first")
        if getattr(self.node.params, "pos_require_pq", False):
            # PQ-only network: the validator must have bound an ML-DSA key
            # (posregisterpq) and this wallet must hold its secret.
            vpq = (v.get("pq") or {}).get("pk")
            if vpq is None:
                raise RPCError(RPC_INVALID_PARAMS,
                               "validator has no PQ key bound — "
                               "run posregisterpq first")
            rec = next((r for r in self.node.wallet._active_pq()
                        if r["pubkey"] == vpq), None)
            if rec is None:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                               "PQ secret key not in this wallet")
            raw = _pos.make_vote_pq(key.priv, rec["sk"], vpq,
                                    self.node.params, int(height), bh)
        else:
            raw = _pos.make_vote(key.priv, self.node.params,
                                 int(height), bh)
        res = pos.add_vote(raw)
        if res.get("accepted"):
            self.node.broadcast_peers("posvote", raw)
        return res

    def posbond(self, amount, address: str | None = None,
                blocks: int = 1000, delegate_address: str | None = None,
                fee_rate=1):
        """Bond ALPHA as a slashable POSBOND position.

        Builds one tx carrying: the POSBOND output (bare CLTV, anyone-
        can-spend after `blocks` from tip — consensus restricts spend
        proceeds to owner, or pool if slashed), the OP_RETURN bond
        payload, and — if this pubkey isn't registered yet — the
        OP_RETURN register payload. `delegate_address` attributes the
        bond's voting weight to another validator (delegation); the
        funder keeps withdrawal rights.
        """
        pos = self.node.pos
        if not pos.enabled:
            raise RPCError(RPC_INVALID_PARAMS, "pos not enabled on this network")
        chain = self.node.chain
        if address is None:
            _, address = self._funded_address()
            if address is None:
                raise RPCError(RPC_WALLET_INSUFFICIENT_FUNDS,
                               "wallet has no spendable outputs")
        key = self.node.wallet._key_for_address(address)
        if key is None:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                           "address not in wallet")
        try:
            sats = int(round(float(amount) * constants.COIN))
        except (TypeError, ValueError):
            raise RPCError(RPC_INVALID_PARAMS, "bad amount")
        if sats < pos.min_bond:
            raise RPCError(RPC_INVALID_PARAMS,
                           f"below minimum bond ({pos.min_bond / constants.COIN:g} ALPHA)")
        blocks = int(blocks)
        if blocks < 1:
            raise RPCError(RPC_INVALID_PARAMS, "blocks must be >= 1")
        unlock = chain.height + blocks
        pub = crypto.serialize_pubkey(key.pubkey_point, True)
        delegate_pub = None
        if delegate_address is not None:
            dkey = self.node.wallet._key_for_address(delegate_address)
            if dkey is not None:
                delegate_pub = crypto.serialize_pubkey(
                    dkey.pubkey_point, True)
            else:
                # Delegating to a validator we don't control: resolve the
                # delegate pubkey from the on-chain registry by matching
                # the address's pubkey-hash against registered validators.
                try:
                    dpkh = _addr_pkh(delegate_address, self.node.chain.params)
                except Exception:
                    raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                                   "delegate address not in wallet or "
                                   "not a registered validator")
                match = next(
                    (pub for pub, v in pos.validators.items()
                     if v.get("pkh") == dpkh
                     or pos._bond_pkh(v) == dpkh), None)
                if match is None:
                    raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                                   "delegate is not a registered validator")
                delegate_pub = match
        outputs = [(_pos.posbond_spk(unlock), sats),
                   (script.script_op_return(
                       _pos.encode_bond(unlock, key.pubkey_hash,
                                        delegate_pub)), 0)]
        if pub not in pos.validators:
            outputs.append((script.script_op_return(
                _pos.encode_register(pub)), 0))
        # Inputs may come from any wallet UTXO — the bond OWNER is the
        # pkh/pubkey in the payload, not the funding source (a third
        # party can bond for a validator, like delegation).
        tx = self.node.wallet.create_transaction(
            chain, outputs, fee_rate, change_address=address)
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "unlock_height": unlock,
                "amount": sats / constants.COIN,
                "delegate": delegate_address,
                "registered": pub in pos.validators}

    def posbonds(self, address: str | None = None):
        """List live POSBOND positions (optionally for one owner address).

        Returns each unspent bond with its unlock height, amount, delegate
        target and whether it has matured — enough for a wallet UI to show
        "stake locked until block N" and to decide when poswithdraw will
        pay out.
        """
        from . import pos as _pos
        posdb = self.node.pos
        if posdb is None or not posdb.enabled:
            raise RPCError(RPC_INVALID_PARAMS,
                           "pos not enabled on this network")
        chain = self.node.chain
        want_pkh = None
        if address is not None:
            try:
                want_pkh = _addr_pkh(address, chain.params)
            except Exception:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "bad address")
        out = []
        for (txid, _v), p in sorted(posdb.positions.items()):
            if want_pkh is not None and p["pkh"] != want_pkh:
                continue
            coin = chain.utxo.get((txid, 0))
            if coin is None or coin.txout.script_pubkey != \
                    _pos.posbond_spk(p["unlock"]):
                continue                      # already spent
            d = p.get("delegate")
            out.append({
                "txid": hash_to_hex(txid),
                "unlock_height": p["unlock"],
                "matured": p["unlock"] <= chain.height,
                "blocks_left": max(0, p["unlock"] - chain.height),
                "amount_sats": coin.txout.value,
                "amount_alpha": coin.txout.value / constants.COIN,
                "delegate": hash_to_hex(d) if d else None,
                "slashed": posdb.is_slashed_position(p),
            })
        out_addr = None
        if address is not None and want_pkh is not None:
            out_addr = address
        rewards = (posdb.delegator_rewards.get(want_pkh, 0)
                   if want_pkh is not None else None)
        return {"height": chain.height, "bonds": out,
                "address": out_addr,
                "delegator_rewards_sats": rewards,
                "delegator_rewards_alpha":
                    (rewards / constants.COIN
                     if rewards is not None else None)}

    def posclaimd(self, payload_hex: str):
        """Submit a delegator reward claim (OP_CLAIMD).

        `payload_hex` is a complete POS|1|OP_CLAIMD payload already signed
        by the bond owner's key (built client-side — this node never sees
        the owner's secret). The node verifies the signature + accrued
        balance, funds the payout from mature validator-pool UTXOs
        (pool key must be in this wallet), and broadcasts.
        """
        from .script import (push_data, script_op_return, script_p2wpkh)
        posdb = self.node.pos
        if posdb is None or not posdb.enabled:
            raise RPCError(RPC_INVALID_PARAMS,
                           "pos not enabled on this network")
        pool_spk = getattr(self.node.params, "validator_pool_spk", None)
        if pool_spk is None:
            raise RPCError(RPC_INVALID_PARAMS, "no validator pool")
        try:
            raw = bytes.fromhex(payload_hex)
        except (TypeError, ValueError):
            raise RPCError(RPC_INVALID_PARAMS, "bad hex")
        if (len(raw) < 5 or raw[:3] != _pos.MAGIC
                or raw[3] != _pos.VERSION or raw[4] != _pos.OP_CLAIMD):
            raise RPCError(RPC_INVALID_PARAMS,
                           "payload is not an OP_CLAIMD claim")
        parsed = _pos.parse_claim(raw[5:])
        if parsed is None:
            raise RPCError(RPC_INVALID_PARAMS, "malformed claim payload")
        pub, amount, pkh, sig = parsed
        if not _pos.verify_claimd(self.node.params, pub, amount, pkh, sig):
            raise RPCError(RPC_INVALID_PARAMS, "bad claim signature")
        opkh = hash160(pub)
        avail = posdb.delegator_rewards.get(opkh, 0)
        if amount > avail:
            raise RPCError(RPC_INVALID_PARAMS,
                           f"claim {amount / constants.COIN:g} ALPHA exceeds "
                           f"accrued {avail / constants.COIN:g}")
        pool_key = next((k for k in self.node.wallet._active_keys()
                         if k.script_p2pkh == pool_spk), None)
        if pool_key is None:
            raise RPCError(RPC_MISC_ERROR,
                           "pool key not present in node wallet")
        chain = self.node.chain
        mature = chain.height - self.node.params.coinbase_maturity
        pool_coins = sorted(
            ((k, c) for k, c in chain.utxo.items()
             if c.txout.script_pubkey == pool_spk
             and c.height <= mature),
            key=lambda kv: -kv[1].txout.value)
        fee = 1000
        chosen, covered = [], 0
        for k, c in pool_coins:
            chosen.append((k, c))
            covered += c.txout.value
            if covered >= amount + fee:
                break
        if covered < amount + fee:
            raise RPCError(RPC_MISC_ERROR,
                           "pool UTXOs cannot cover claim + fee")
        change = covered - amount - fee
        tx = Transaction(version=2,
                         vin=[TxIn(OutPoint(txid, n))
                              for (txid, n), _ in chosen],
                         vout=[TxOut(0, script_op_return(raw)),
                               TxOut(amount, script_p2wpkh(pkh))],
                         locktime=0)
        if change > 0:
            tx.vout.append(TxOut(change, pool_spk))
        for i, (_, coin) in enumerate(chosen):
            sighash = tx.signature_hash(pool_spk, i, SIGHASH_ALL)
            sig_der = crypto.ecdsa_sign_der(sighash, pool_key.priv) \
                + b"\x01"
            tx.vin[i].script_sig = (push_data(sig_der)
                                    + push_data(pool_key.pubkey))
        self.node.submit_tx(tx)
        return {"txid": tx.txid_hex(), "amount": amount / constants.COIN,
                "payee_pkh": pkh.hex()}

    def poswithdraw(self, address: str | None = None, fee_rate=1):
        """Withdraw matured POSBOND positions back to the bond owner.

        A POSBOND output is bare CLTV — anyone may spend it once matured,
        but consensus only lets the proceeds pay the owner's own scripts
        (or the pool if slashed), so this needs no signature. With
        `address`, only that owner's matured positions are swept; without
        it, every matured position is swept, one tx per owner pkh.
        """
        from . import pos as _pos
        from .script import script_p2wpkh
        chain = self.node.chain
        posdb = self.node.pos
        if posdb is None or not posdb.enabled:
            raise RPCError(RPC_INVALID_PARAMS,
                           "pos not enabled on this network")
        height = chain.height
        want_pkh = None
        if address is not None:
            try:
                want_pkh = _addr_pkh(address, chain.params)
            except Exception:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                               "bad address")
        groups: dict[bytes, list] = {}
        for (txid, _v), p in posdb.positions.items():
            if p["unlock"] > height:
                continue                      # not yet mature
            if want_pkh is not None and p["pkh"] != want_pkh:
                continue
            coin = chain.utxo.get((txid, 0))
            if coin is None or coin.txout.script_pubkey != \
                    _pos.posbond_spk(p["unlock"]):
                continue                      # already spent / not a bond
            groups.setdefault(p["pkh"], []).append(
                (txid, p["unlock"], coin.txout.value))
        if not groups:
            return {"txids": [], "withdrawn": 0.0,
                    "message": "no matured bond positions"}
        fee_rate = max(1, int(fee_rate))
        txids, total = [], 0
        for pkh, items in groups.items():
            ins = sum(v for _, _, v in items)
            nin = len(items)
            fee = fee_rate * (10 + 148 * nin + 34)
            if ins <= fee:
                continue
            tx = Transaction(version=2)
            tx.locktime = max(u for _, u, _ in items)
            for txid, _u, _v in items:
                tx.vin.append(TxIn(OutPoint(txid, 0),
                                   sequence=0xFFFFFFFD))
            tx.vout = [TxOut(ins - fee, script_p2wpkh(pkh))]
            self.node.submit_tx(tx)
            txids.append(tx.txid_hex())
            total += ins - fee
        return {"txids": txids, "withdrawn": coins(total),
                "positions": sum(len(v) for v in groups.values())}

    # -- mining -------------------------------------------------------------------
    def generatetoaddress(self, nblocks: int, address: str,
                          extranonce: int = 0, maxtries: int = 0):
        # synchronous PoW grinding — cap per call so one request can't pin
        # the RPC thread forever on an easy-difficulty chain
        nblocks = int(nblocks)
        if nblocks < 1 or nblocks > 1000:
            raise RPCError(RPC_INVALID_PARAMS,
                           "nblocks must be 1..1000")
        now_g = __import__("time").time()
        hits = [t for t in self.__class__._gen_rl
                if now_g - t < 60]
        self.__class__._gen_rl = hits
        # Local miners open one RPC call per CPU thread. A 6/min cap
        # stopped those threads and left most of the machine idle.
        if len(hits) >= 256:
            raise RPCError(RPC_INVALID_PARAMS,
                           "generatetoaddress rate limit (256/min)")
        hits.append(now_g)
        try:
            spk = script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        peer_h = 0
        for p in self.node.peer_snapshot():
            if getattr(p, "handshake_done", False):
                peer_h = max(peer_h, int(getattr(p, "best_height", 0) or 0))
        our_h = self.node.chain.height
        if peer_h > our_h + 6:
            raise RPCError(
                RPC_MISC_ERROR,
                f"still syncing — this node is at {our_h}, a peer has "
                f"{peer_h}. Mining now would build a side chain.")
        hashes = []
        for _ in range(nblocks):
            block = self.node.generate_block(
                spk, extranonce=int(extranonce),
                max_tries=int(maxtries) or None)
            hashes.append(block.hash_hex())
        return hashes

    def generate(self, nblocks: int = 1):
        addr = self.node.wallet.new_address("bech32")
        return self.generatetoaddress(nblocks, addr)

    # -- remote/browser mining (getwork) ----------------------------------------
    _work_cache: dict = {}
    _work_rl: dict = {}   # address -> last getwork timestamp (rate limit)
    _submit_rl: dict = {}  # address -> [submit timestamps] (rate limit)
    _gen_rl: list = []     # generatetoaddress call timestamps

    def getwork(self, address: str, pool: bool = False):
        """Return a block template for external/browser mining.
        Header is 76 bytes; the caller hashes `data` + nonce (4B LE).
        pool=True: coinbase pays the pool address; miner gets pro-rata
        credit for verified shares (see submitwork kind=share)."""
        import secrets as _sec, time as _t
        try:
            spk = script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        if pool:
            # validate miner address for share credit, but pay coinbase
            # to the pool payout address instead
            try:
                pool_spk = script.script_for_address(
                    self.node.pool.payout_address(), self.node.params)
            except ValueError:
                raise RPCError(RPC_INVALID_ADDRESS_OR_KEY,
                               "bad pool payout address")
            spk = pool_spk
        peer_h = 0
        snapshot = getattr(self.node, "peer_snapshot", None)
        for p in (snapshot() if callable(snapshot) else []):
            if getattr(p, "handshake_done", False):
                peer_h = max(peer_h, int(getattr(p, "best_height", 0) or 0))
        our_h = self.node.chain.height
        if peer_h > our_h + 6:
            raise RPCError(
                RPC_MISC_ERROR,
                f"still syncing — this node is at {our_h}, a peer has "
                f"{peer_h}. Mining now would build a side chain.")
        # rate limit: max 1 template per 2s per address (anti-spam/DoS)
        now = _t.time()
        cls = self.__class__
        if now - cls._work_rl.get(address, 0) < 2:
            raise RPCError(RPC_INVALID_PARAMS, "rate limited — try again shortly")
        cls._work_rl[address] = now
        if len(cls._work_rl) > 10000:
            cls._work_rl.clear()
        block = self.node.get_block_template(spk)
        wid = _sec.token_hex(8)
        self.__class__._work_cache[wid] = {
            "block": block, "addr": address, "pool": bool(pool),
            "pool_target": (self.node.pool.pool_target(block.header.bits)
                            if pool else None),
            "seen": set(), "time": now,
        }
        if len(self.__class__._work_cache) > 64:      # bound the cache
            # evict the OLDEST entry — dict.popitem() is LIFO and would
            # delete the workid we just issued, making every getwork
            # past 64 outstanding templates instantly unsubmittable
            self.__class__._work_cache.pop(
                next(iter(self.__class__._work_cache)))
        hdr = block.header.serialize()
        height = self.node.chain.height + 1
        subsidy_sats = self.node.chain.subsidy(height)
        reward_sats = block.txs[0].total_output_value()
        version = block.header.version
        resp = {
            "workid": wid,
            "data": hdr[:-4].hex(),                    # first 76 bytes
            "target": "%064x" % compact_to_target(block.header.bits),
            "version": version,
            # browsers must hash sha3_256(sha256d(header)) on v2 work;
            # sha256d alone never meets check_pow
            "pow": ("sha3-256" if version >= constants.POW_V2_MIN_VERSION
                    else "sha256d"),
            "height": height,
            "subsidy": coins(subsidy_sats),
            "fees": coins(max(0, reward_sats - subsidy_sats)),
            "reward": coins(reward_sats),
            "reward_sats": reward_sats,
        }
        if pool:
            resp["pool_target"] = "%064x" % self.node.pool.pool_target(
                block.header.bits)
            resp["pool"] = True
        return resp

    def submitwork(self, workid: str, nonce):
        """Submit nonce(s) for a getwork template.
        nonce may be an int or a list of ints.
        For pool workids, nonces meeting pool_target (but not the block
        target) are credited as shares; a nonce meeting the block target
        submits the block and distributes the reward pro-rata."""
        entry = self.__class__._work_cache.get(workid)
        if entry is None:
            raise RPCError(RPC_INVALID_PARAMS, "unknown/expired workid")
        block = entry["block"]
        nonces = nonce if isinstance(nonce, list) else [nonce]
        # bound per-call work: each nonce costs a sha256d — an unbounded
        # list is a CPU DoS vector
        MAX_NONCES_PER_CALL = 8192
        if len(nonces) > MAX_NONCES_PER_CALL:
            raise RPCError(RPC_INVALID_PARAMS,
                           f"too many nonces (max {MAX_NONCES_PER_CALL})")
        # per-address submit rate limit (shares spam costs hash checks)
        now_s = __import__("time").time()
        rl = self.__class__._submit_rl
        hits = [t for t in rl.get(entry["addr"], []) if now_s - t < 60]
        if len(hits) >= 30:
            raise RPCError(RPC_INVALID_PARAMS,
                           "submit rate limit exceeded")
        hits.append(now_s)
        rl[entry["addr"]] = hits
        if len(rl) > 10000:
            rl.clear()
        shares_accepted = 0
        shares_rejected = 0
        stale = (block.header.prev_hash != self.node.chain.tip.hash)
        target = block.header.target()
        tb = target.to_bytes(32, "big")
        from .block import pow_digest as _pow_digest
        version = block.header.version
        hdr = bytearray(block.header.serialize())
        pool_tb = None
        if entry.get("pool_target"):
            pool_tb = entry["pool_target"].to_bytes(32, "big")
        seen = entry["seen"]
        block_nonce = None
        for n in nonces:
            n = int(n) & 0xFFFFFFFF
            hdr[76:80] = n.to_bytes(4, "little")
            digest = _pow_digest(bytes(hdr), version)[::-1]
            if digest <= tb:
                block_nonce = n          # block solutions bypass share dedup
                break
            if n in seen or len(seen) > 200000:
                shares_rejected += 1
                continue
            seen.add(n)
            if pool_tb is not None and digest <= pool_tb and not stale:
                self.node.pool.add_share(entry["addr"])
                shares_accepted += 1
            else:
                shares_rejected += 1
        out = {"shares_accepted": shares_accepted,
               "shares_rejected": shares_rejected,
               "stale": stale}
        if block_nonce is None:
            return out
        # full block solution — submit it
        self.__class__._work_cache.pop(workid, None)
        block.header.nonce = block_nonce
        if stale:
            out["error"] = "stale block template"
            return out
        height = self.node.chain.height + 1
        if not block.header.check_pow(self.node.chain._pow_limit_at(height)):
            raise RPCError(RPC_INVALID_PARAMS,
                           "nonce does not meet target")
        subsidy_sats = self.node.chain.subsidy(height)
        reward_sats = block.txs[0].total_output_value()
        self.node.submit_block(block)
        new_height = self.node.chain.height
        out.update({
            "hash": block.hash_hex(), "height": new_height, "accepted": True,
            "subsidy": coins(subsidy_sats),
            "fees": coins(max(0, reward_sats - subsidy_sats)),
            "reward": coins(reward_sats),
            "reward_sats": reward_sats,
        })
        # credit pool shares ONLY if this block actually became the active
        # tip — a valid-but-side-chain block must not pay out
        if entry.get("pool") and self.node.chain.tip.hash == block.hash():
            payout = self.node.pool.on_block(new_height, reward_sats)
            out["pool_payouts"] = len(payout)
            out["pool_total_sats"] = sum(payout.values())
        return out

    def poolinfo(self, address: str | None = None):
        """Pool share/credit info. With address: that miner's pending."""
        return self.node.pool.info(address)

    def poolpayout(self):
        """Pay every matured pool credit now (operator)."""
        sent = self.node.pool.due_payouts(self.node.chain)
        info = self.node.pool.info()
        return {
            "sent": sent,
            "count": len(sent),
            "paid_total_sats": info.get("paid_total_sats"),
            "pending_sats": info.get("pending_sats"),
            "vested_sats": info.get("vested_sats"),
            "wallet_locked": info.get("wallet_locked"),
            "last_payout_error": info.get("last_payout_error"),
        }

    def setpooladdress(self, address: str):
        """Set the pool coinbase payout address (operator)."""
        try:
            script.script_for_address(address, self.node.params)
        except ValueError:
            raise RPCError(RPC_INVALID_ADDRESS_OR_KEY, "invalid address")
        self.node.pool.set_payout(address)
        return {"payout": address}

    # -- getblocktemplate / submitblock (Bitcoin's real mining protocol) --------
    # GBT longpoll: hold the request until the work state changes
    # (new tip or mempool change) or the timeout expires — same idea as
    # Bitcoin Core's longpollid so miners stop hashing stale templates.
    _LONGPOLL_TIMEOUT = 60.0

    def getblocktemplate(self, params=None):
        """Bitcoin-style block template. The miner builds their own coinbase
        (their payout address) and submits the assembled block via submitblock.
        Accepts {"rules": ["longpoll"], "longpollid": "..."} — the call then
        blocks until tip/mempool state changes or ~60s elapse.
        """
        import secrets as _sec, time as _t
        longpoll = False
        longpollid = None
        if isinstance(params, dict):
            rules = params.get("rules") or []
            longpoll = ("longpoll" in rules) or bool(params.get("longpoll"))
            longpollid = params.get("longpollid")
        if longpoll:
            def _sig():
                tip = self.node.chain.tip
                return (tip.hash, tip.height, len(self.node.mempool.txs))
            sig0 = _sig()
            deadline = _t.time() + self._LONGPOLL_TIMEOUT
            while _t.time() < deadline and not self.node.stopped:
                _t.sleep(0.5)
                if _sig() != sig0:
                    break
        payout = self.node.wallet.new_address("bech32")
        reserved = _sec.token_bytes(32)
        blk = self.node.get_block_template(
            script.script_for_address(payout, self.node.params),
            reserved=reserved)
        tip = self.node.chain.tip
        height = tip.height + 1
        subsidy_sats = self.node.chain.subsidy(height)
        coinbase_sats = blk.txs[0].total_output_value()
        txs = []
        for tx in blk.txs[1:]:
            fee = 0
            for vin in tx.vin:
                c = self.node.chain.get_utxo(vin.prevout.txid, vin.prevout.vout)
                if c is not None:
                    fee += c.txout.value
            fee -= tx.total_output_value()
            txs.append({
                "data": tx.serialize().hex(),
                "txid": tx.txid_hex(),
                "hash": hash_to_hex(tx.wtxid()),
                "depends": [],
                "fee": coins(fee),
                "weight": tx.weight(),
            })
        resp = {
            "version": blk.header.version,
            "previousblockhash": hash_to_hex(tip.hash),
            "transactions": txs,
            "coinbaseaux": {"flags": "", "default_witness_commitment": reserved.hex()},
            "target": "%064x" % compact_to_target(blk.header.bits),
            "mintime": tip.median_time_past() + 1,
            "mutable": ["time", "prevblock", "transactions"],
            "noncerange": "00000000ffffffff",
            "sigoplimit": constants.MAX_BLOCK_SIGOPS_COST,
            "weightlimit": constants.MAX_BLOCK_WEIGHT,
            "curtime": now(),
            "bits": "%08x" % blk.header.bits,
            "height": height,
            "capabilities": (["proposal", "longpoll"] if longpoll
                             else ["proposal"]),
            "subsidy": coins(subsidy_sats),
            "fees": coins(max(0, coinbase_sats - subsidy_sats)),
            "coinbasevalue": coins(coinbase_sats),
        }
        if longpoll:
            resp["longpollid"] = longpollid or _sec.token_hex(8)
        if any(tx.has_witness() for tx in blk.txs[1:]):
            resp["rules"] = ["segwit"]
        return resp

    def submitblock(self, params):
        """Accept a hex-encoded block assembled by an external miner."""
        if not params or not isinstance(params[0], str):
            raise RPCError(RPC_INVALID_PARAMS, "expected hex block")
        try:
            block = Block.deserialize(bytes.fromhex(params[0]))
        except Exception as e:
            raise RPCError(RPC_DESERIALIZATION_ERROR, f"bad block: {e}")
        try:
            self.node.submit_block(block)
        except Exception as e:
            return {"reject-reason": str(e)}
        return {"hash": block.hash_hex(), "accepted": True}

    def getmininginfo(self):
        from . import miner as _miner
        local = _miner.local_hashps()
        # External miners hash outside the node and write the rate they
        # actually measured. Prefer that fresh reading over the node's
        # own grind counter, which stays at zero while they mine.
        data_dir = getattr(self.node, "data_dir", None)
        if data_dir:
            try:
                with open(os.path.join(data_dir, "miner-status.json")) as sf:
                    st = json.load(sf)
                if time.time() - float(st.get("updated") or 0) <= 30:
                    local = max(local, float(st.get("hashrate") or 0))
            except (OSError, ValueError, TypeError):
                pass
        return {
            "blocks": self.node.chain.height,
            "difficulty": difficulty(self.node.chain.tip.header.bits,
                                     self.node.params),
            "networkhashps": local,
            "localhashps": local,
            "pooledtx": len(self.node.mempool),
            "chain": self.node.params.name,
        }

    # -- network ------------------------------------------------------------------
    def addnode(self, nodeaddr: str):
        if ":" in nodeaddr:
            ip, port = nodeaddr.rsplit(":", 1)
            port = int(port)
        else:
            ip, port = nodeaddr, self.node.params.default_port
        ok = self.node.connect(ip, port)
        if not ok:
            raise RPCError(RPC_MISC_ERROR, "could not connect")
        return None

    def getpeerinfo(self):
        now_t = time.time()
        out = []
        for p in self.node.peer_snapshot():
            out.append({
                "addr": f"{p.addr[0]}:{p.addr[1]}",
                "inbound": p.inbound,
                "handshake": p.handshake_done,
                "version": p.peer_version.get("version"),
                "subver": (p.peer_version.get("user_agent") or b"").decode(
                    "utf-8", "replace"),
                "startingheight": getattr(p, "best_height", 0)
                    or p.peer_version.get("start_height", 0),
                "services": p.peer_version.get("services"),
                "connection_time": int(now_t - p.connected_at),
            })
        return out

    def getbanlist(self):
        """Currently banned peers (ip -> seconds remaining)."""
        now_t = time.time()
        return [{"address": ip,
                 "ban_seconds_remaining": int(until - now_t)}
                for ip, until in self.node.banned.items() if until > now_t]

    def getconnectioncount(self):
        return self.node.handshaken_count()

    def getnetworkinfo(self):
        return {
            "version": 70015,
            "subversion": "/Alpha:0.1.0/",
            "protocolversion": 70015,
            "localservices": "0000000000000409",
            "connections": len(self.node.peers),
            "networkactive": True,
        }

    # -- PSBT (BIP174) -----------------------------------------------------------
    def createpsbt(self, outputs: dict, locktime: int = 0):
        """Create an unfunded PSBT spending nothing (caller fills inputs)."""
        from . import psbt as _psbt
        tx = Transaction.deserialize(
            bytes.fromhex(self.createrawtransaction([], outputs)))
        tx.locktime = int(locktime)
        return _psbt.PSBT(tx).to_base64()

    def walletcreatefundedpsbt(self, outputs: dict, conf_target: int = 6):
        """Build + fund a PSBT from the wallet."""
        from . import psbt as _psbt
        tx = self.node.wallet.create_transaction(
            self.node.chain,
            [(a, sats(v)) for a, v in outputs.items()])
        p = _psbt.PSBT(tx)
        for n_in, txin in enumerate(tx.vin):
            coin = self.node.chain.utxo.get(txin.prevout.key())
            if coin is not None:
                p.set_witness_utxo(n_in, coin.txout)
        return p.to_base64()

    def walletprocesspsbt(self, b64: str):
        """Sign what we can in a PSBT. Returns updated PSBT."""
        from . import psbt as _psbt
        p = _psbt.PSBT.from_base64(b64)
        complete = True
        for n_in in range(len(p.tx.vin)):
            spk_txo = p.input_utxo_spk(n_in)
            if spk_txo is None:
                complete = False
                continue
            typ, data = script.solver(spk_txo.script_pubkey)
            try:
                key = self.node.wallet._key_for_script(
                    spk_txo.script_pubkey)
                if key is None:
                    complete = False
                    continue
                val = p.input_value(n_in)
                spk = spk_txo.script_pubkey
                if typ == script.TX_WITNESS_V1_TAPROOT:
                    from . import schnorr
                    amounts = [p.input_value(i)
                               for i in range(len(p.tx.vin))]
                    spks = [p.input_utxo_spk(i).script_pubkey
                            for i in range(len(p.tx.vin))]
                    sighash = p.tx.signature_hash_v1(
                        n_in, amounts, spks, 0x00)
                    sig = schnorr.schnorr_sign(
                        sighash, schnorr.taproot_tweak(key.priv))
                    p.add_partial_sig(n_in, b"", sig)
                elif typ == script.TX_WITNESS_V0_KEYHASH:
                    code = script.script_p2pkh(data)
                    sh = p.tx.signature_hash_v0(code, n_in, val, SIGHASH_ALL)
                    sig = crypto.ecdsa_sign_der(sh, key.priv) + b"\x01"
                    p.add_partial_sig(n_in, key.pubkey, sig)
                elif typ in (script.TX_PUBKEYHASH, script.TX_PUBKEY):
                    sh = p.tx.signature_hash(spk, n_in, SIGHASH_ALL)
                    sig = crypto.ecdsa_sign_der(sh, key.priv) + b"\x01"
                    p.add_partial_sig(n_in, key.pubkey, sig)
                else:
                    complete = False
            except Exception:
                complete = False
        return {"psbt": p.to_base64(), "complete": complete}

    def finalizepsbt(self, b64: str):
        """Finalize all inputs and extract the raw transaction."""
        from . import psbt as _psbt
        p = _psbt.PSBT.from_base64(b64)
        try:
            p.finalize()
        except Exception as e:
            raise RPCError(RPC_MISC_ERROR, f"finalize failed: {e}")
        return {"hex": p.extract().serialize(include_witness=True).hex(),
                "complete": True}

    def combinepsbt(self, psbts: list):
        from . import psbt as _psbt
        ps = [_psbt.PSBT.from_base64(b) for b in psbts]
        ps[0].combine(*ps[1:])
        return ps[0].to_base64()

    def decodepsbt(self, b64: str):
        from . import psbt as _psbt
        p = _psbt.PSBT.from_base64(b64)
        return {"tx": tx_to_json(p.tx, self.node.params),
                "inputs": [
                    {"has_utxo": any(k[:1] == bytes([0]) or k[:1] == bytes([1])
                                     for k in inp),
                     "partial_sigs": len(p.partial_sigs(i))}
                    for i, inp in enumerate(p.inputs)]}

    # -- descriptors + filters --------------------------------------------------
    def getdescriptorinfo(self, descriptor: str):
        from . import descriptors
        spk = descriptors.expand(descriptor, self.node.params)
        return {"descriptor": descriptor,
                "scriptpubkey": spk.hex(),
                "type": descriptors.descriptor_type(descriptor)}

    def deriveaddresses(self, descriptor: str, range_: int = 1):
        from . import descriptors
        spk = descriptors.expand(descriptor, self.node.params)
        dest = script.extract_destination(spk, self.node.params)
        return [dest] * range_ if dest else []

    def getblockfilter(self, blockhash: str, filtertype: str = "basic"):
        """BIP158 compact filter for a block."""
        from . import filters as _f
        block = self.node.chain.get_block(hex_to_hash(blockhash))
        if block is None:
            raise RPCError(RPC_INVALID_PARAMS, "block not found")
        key = int.from_bytes(block.header.hash()[:16], "little")
        filt, n = _f.block_filter(block, key)
        return {"filter": filt.hex(), "header": block.header.hash().hex(),
                "type": filtertype, "block_hash": block.header.hash().hex()}

    def estimatesmartfee(self, conf_target: int = 6, estimate_mode: str = "CONSERVATIVE"):
        return {"feerate": self.node.mempool.estimate_fee(conf_target),
                "blocks": conf_target}

    def stop(self):
        threading.Thread(target=self.node.stop, daemon=True).start()
        return "Alpha node stopping"


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------
def make_handler(rpc: RPCMethods, auth: str | None = None):
    """HTTP handler. HTTP Basic auth is REQUIRED -- same scheme bitcoind
    uses with its .cookie file. If `auth` is not configured the server
    fails closed (every request gets 401): an unauthenticated RPC port
    exposes wallet keys and mining methods to anyone who can reach it."""
    expected = ("Basic " + __import__("base64").b64encode(
        auth.encode()).decode()) if auth else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _authorized(self) -> bool:
            # fail closed: no configured credentials => deny everything
            if expected is None:
                self.send_response(401)
                self.send_header("WWW-Authenticate",
                                 'Basic realm="alphad"')
                self.end_headers()
                return False
            # constant-time compare — cookie auth must not leak via timing
            auth = self.headers.get("Authorization", "")
            if hmac.compare_digest(auth, expected):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="alphad"')
            self.end_headers()
            return False

        # -- bitcoind-compatible REST endpoints ----------------------------------
        def do_GET(self):
            if not self._authorized():
                return
            try:
                result = self._rest(self.path)
            except RPCError as e:
                self._reply({"error": {"code": e.code, "message": str(e)}}, 404)
                return
            except Exception as e:  # noqa: BLE001
                self._reply({"error": {"code": -1, "message": str(e)}}, 500)
                return
            if result is None:
                self._reply({"error": {"code": -5,
                                       "message": "not found"}}, 404)
            else:
                self._reply(result)

        def _rest(self, path: str):
            parts = [p for p in path.split("/") if p]
            if not parts or parts[0] != "rest":
                return None
            route = parts[1:]
            if route == ["chaininfo.json"]:
                return rpc.getblockchaininfo()
            if route == ["mempool", "info.json"]:
                return rpc.getmempoolinfo()
            if route == ["mempool", "contents.json"]:
                return {"txids": rpc.getrawmempool(),
                        "size": len(rpc.node.mempool)}
            if len(route) == 2 and route[0] == "block" \
                    and route[1].endswith(".json"):
                return rpc.getblock(route[1][:-5], 2)
            if len(route) == 3 and route[0] == "block" \
                    and route[1] == "notxdetails" \
                    and route[2].endswith(".json"):
                return rpc.getblock(route[2][:-5], 1)
            if len(route) == 3 and route[0] == "headers" \
                    and route[2].endswith(".json"):
                count = int(route[1])
                entry = rpc.node.chain.index.get(
                    hex_to_hash(route[2][:-5]))
                if entry is None:
                    return None
                out = []
                e = entry
                while e and len(out) < count:
                    out.append(rpc.getblockheader(hash_to_hex(e.hash)))
                    e = e.parent
                return out
            if len(route) == 2 and route[0] == "tx" \
                    and route[1].endswith(".json"):
                return rpc.getrawtransaction(route[1][:-5], True)
            if len(route) == 2 and route[0] == "utxo" \
                    and route[1].endswith(".json"):
                txid_n = route[1][:-5]
                txid, n = txid_n.rsplit("-", 1)
                return rpc.gettxout(txid, int(n))
            if route == ["tokens.json"]:
                return rpc.listtokens()
            if len(route) == 2 and route[0] == "token" \
                    and route[1].endswith(".json"):
                return rpc.gettokeninfo(route[1][:-5])
            return None

        def do_POST(self):
            if not self._authorized():
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self._reply({"jsonrpc": "2.0", "id": None, "result": None,
                             "error": {"code": RPC_PARSE_ERROR,
                                       "message": "parse error"}})
                return
            method = body.get("method", "")
            params = body.get("params", [])
            if not isinstance(params, (list, tuple)):
                params = [params]
            fn = getattr(rpc, method, None)
            if (method in SENSITIVE_METHODS
                    and not getattr(rpc, "sensitive_enabled", True)):
                err = {"code": RPC_METHOD_NOT_FOUND,
                       "message": "method disabled on this node "
                                  "(--no-sensitive-rpc)"}
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None, "error": err})
                return
            if fn is None or method.startswith("_"):
                err = {"code": RPC_METHOD_NOT_FOUND,
                       "message": "method not found"}
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None, "error": err})
                return
            try:
                result = fn(*params)
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": result, "error": None})
            except RPCError as e:
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None,
                             "error": {"code": e.code, "message": str(e)}})
            except _wallet.WalletLocked as e:
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None,
                             "error": {"code": -13,
                                       "message": str(e)}})
            except TypeError as e:
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None,
                             "error": {"code": RPC_INVALID_PARAMS,
                                       "message": str(e)}})
            except Exception as e:  # noqa: BLE001
                self._reply({"jsonrpc": "2.0", "id": body.get("id"),
                             "result": None,
                             "error": {"code": RPC_MISC_ERROR,
                                       "message": str(e)}})

        def _reply(self, obj, status: int = 200):
            data = json.dumps(obj).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except ConnectionError:
                pass

    return Handler


def serve(node, host: str, port: int,
          auth: str | None = None,
          sensitive: bool = True) -> ThreadingHTTPServer:
    rpc = RPCMethods(node)
    rpc.sensitive_enabled = bool(sensitive)
    httpd = ThreadingHTTPServer((host, port), make_handler(rpc, auth))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def call(host: str, port: int, method: str, params=None,
         auth: str | None = None):
    """Client helper used by alpha-cli / alphaweb."""
    import base64
    import urllib.request
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                       "params": params or []}).encode()
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = ("Basic " + base64.b64encode(
            auth.encode()).decode())
    req = urllib.request.Request(f"http://{host}:{port}/", data=body,
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=600) as resp:
        out = json.loads(resp.read())
    if out.get("error"):
        raise RPCError(out["error"]["code"], out["error"]["message"])
    return out.get("result")


def get_cookie(datadir: str) -> str | None:
    """Read a bitcoind-style .cookie file ("user:pass")."""
    try:
        with open(os.path.join(datadir, ".cookie")) as f:
            return f.read().strip()
    except OSError:
        return None


def make_cookie(datadir: str) -> str:
    """Create the cookie file if missing (bitcoind behavior)."""
    import secrets
    path = os.path.join(datadir, ".cookie")
    existing = get_cookie(datadir)
    if existing:
        return existing
    os.makedirs(datadir, exist_ok=True)
    cred = f"__cookie__:{secrets.token_hex(32)}"
    with open(path, "w") as f:
        f.write(cred)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return cred
