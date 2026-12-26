"""Consensus-rule tests: halving boundary, P2SH multisig, P2PK, difficulty
retarget math, and supply invariants on regtest.
"""

import struct
import unittest
from dataclasses import replace

from alpha import constants, crypto, miner, rpc, script
from alpha.blockchain import Blockchain
from alpha.mempool import Mempool
from alpha.transaction import OutPoint, Transaction, TxIn, TxOut
from alpha.utils import hash160, sha256d
from alpha.wallet import Wallet, WalletKey


def chain():
    return Blockchain(constants.REGTEST)


def mine(chain, key, n=1):
    for _ in range(n):
        b = miner.create_block_template(chain, None, key.script_p2wpkh)
        assert miner.mine_block(b, chain.params.pow_limit_bits)
        chain.add_block(b)


class _RPCNode:
    def __init__(self):
        self.params = constants.REGTEST
        self.chain = Blockchain(self.params)
        self.mempool = Mempool(self.chain)
        self.wallet = Wallet(self.params)

    def get_block_template(self, payout_script, **kwargs):
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return miner.create_block_template(self.chain, self.mempool,
                                           payout_script, **kwargs)

    def submit_block(self, block):
        self.chain.add_block(block)
        self.mempool.remove_for_block(block)


def _nonce_for(work):
    from alpha.block import pow_digest
    prefix = bytes.fromhex(work["data"])
    version = struct.unpack("<i", prefix[:4])[0]
    target = int(work["target"], 16)
    for n in range(1_000_000):
        if int.from_bytes(
                pow_digest(prefix + struct.pack("<I", n), version),
                "little") <= target:
            return n
    raise AssertionError("no valid nonce found")


class TestHalving(unittest.TestCase):
    def test_subsidy_schedule(self):
        c = chain()
        self.assertEqual(c.subsidy(0), 50 * constants.COIN)
        # regtest halves every 150 blocks (like Bitcoin Core regtest)
        self.assertEqual(c.subsidy(149), 50 * constants.COIN)
        self.assertEqual(c.subsidy(150), 25 * constants.COIN)
        self.assertEqual(c.subsidy(300), 1_250_000_000)  # 12.5 coins
        self.assertEqual(c.subsidy(150 * 32), 1)             # 1 alphasat
        self.assertEqual(c.subsidy(150 * 33), 0)

    def test_mainnet_schedule(self):
        """ALPHA emission: 10 ALPHA, halving every 1,051,200 blocks,
        hard truncation at last_issuance_height (exact 21M cap)."""
        c = Blockchain(constants.MAINNET)
        self.assertEqual(c.subsidy(0), 10 * constants.COIN)
        self.assertEqual(c.subsidy(1_051_199), 10 * constants.COIN)
        self.assertEqual(c.subsidy(1_051_200), 5 * constants.COIN)
        self.assertEqual(c.subsidy(2_102_400), 250_000_000)  # 2.5 ALPHA
        self.assertEqual(
            c.subsidy(constants.ALPHA_LAST_ISSUANCE_HEIGHT - 1),
            constants.ALPHA_INITIAL_SUBSIDY >> 9)   # era 9, truncated era
        self.assertEqual(
            c.subsidy(constants.ALPHA_LAST_ISSUANCE_HEIGHT), 0)
        self.assertEqual(c.subsidy(20_000_000), 0)

    def test_mainnet_total_issuance_exactly_21m(self):
        """Integer-exact: sum of all subsidies == MAX_MONEY, no dust."""
        c = Blockchain(constants.MAINNET)
        era_blocks = constants.ALPHA_HALVING_INTERVAL
        last = constants.ALPHA_LAST_ISSUANCE_HEIGHT
        total = 0
        for era in range(10):
            era_start = era * era_blocks
            era_end = min((era + 1) * era_blocks, last)
            if era_end <= era_start:
                break
            total += (era_end - era_start) * c.subsidy(era_start)
            # Subsidy is constant inside an era, so the era-end total is
            # the high-water mark of every height in that era.
            self.assertEqual(c.subsidy(era_end - 1), c.subsidy(era_start))
            self.assertLessEqual(total, constants.MAX_MONEY)
        self.assertEqual(total, constants.MAX_MONEY)


class TestFractionalSubsidy(unittest.TestCase):
    def test_coinbase_pays_decimal_alpha(self):
        """Subsidies are integer alphasats, so rewards can be fractional ALPHA."""
        params = replace(constants.REGTEST, halving_interval=1)
        c = Blockchain(params)
        key = WalletKey(1)
        for _ in range(2):
            b = miner.create_block_template(c, None, key.script_p2wpkh)
            assert miner.mine_block(b, params.pow_limit_bits)
            c.add_block(b)
        cb = c.get_block(c.tip.hash).txs[0]
        # height 2 with halving_interval=1 -> 50 ALPHA / 2^2 = 12.5 ALPHA.
        # Regtest has a validator pool script: coinbase splits subsidy into
        # payout (vout[0]) + pool share (vout[1]) — see alpha/pos.pool_share.
        from alpha.pos import pool_share
        pool = pool_share(params, c.subsidy(2), 0)
        self.assertEqual(cb.vout[0].value, 1_250_000_000 - pool)
        self.assertEqual(cb.vout[1].value, pool)
        self.assertEqual(cb.vout[1].script_pubkey,
                         params.validator_pool_spk)
        self.assertEqual(c.subsidy(2), 1_250_000_000)


class TestMiningRPC(unittest.TestCase):
    def test_getwork_submitwork_reports_exact_reward(self):
        node = _RPCNode()
        methods = rpc.RPCMethods(node)
        addr = node.wallet.new_address()
        work = methods.getwork(addr)
        self.assertEqual(work["pow"], "sha3-256")
        self.assertGreaterEqual(work["version"], constants.POW_V2_MIN_VERSION)
        self.assertEqual(work["reward_sats"],
                         constants.REGTEST.initial_subsidy)
        self.assertEqual(work["subsidy"], 50.0)
        nonce = _nonce_for(work)
        res = methods.submitwork(work["workid"], nonce)
        self.assertTrue(res["accepted"])
        self.assertEqual(res["reward_sats"],
                         constants.REGTEST.initial_subsidy)
        self.assertEqual(res["reward"], 50.0)
        self.assertEqual(res["fees"], 0.0)


class TestDifficulty(unittest.TestCase):
    def test_retarget_math(self):
        """Blocks arriving 2x too fast -> difficulty target ~halves at the
        2016-block boundary (Bitcoin's exact retarget rule)."""
        from alpha.block import Block, BlockHeader
        from alpha import utils
        # REGTEST has pow_no_retargeting=True — clone params with
        # retargeting enabled to exercise the math itself.
        params = replace(constants.REGTEST, pow_no_retargeting=False)
        c = Blockchain(params)
        key = WalletKey(3)
        spacing = c.params.pow_target_spacing // 2   # 5-minute blocks
        for i in range(2016):
            entry = c.tip
            cb = miner.create_coinbase(i + 1, c.params, key.script_p2wpkh, 0)
            b = Block(BlockHeader(
                version=1, prev_hash=entry.hash, merkle=cb.txid(),
                timestamp=entry.header.timestamp + spacing,
                bits=c.next_work_required(entry), nonce=0), [cb])
            assert miner.mine_block(b, c.params.pow_limit_bits)
            c.add_block(b)
        # block 2016 carried the retargeted difficulty
        new_target = utils.compact_to_target(c.tip.header.bits)
        limit = utils.compact_to_target(c.params.pow_limit_bits)
        ratio = limit / new_target
        self.assertGreater(ratio, 1.8)
        self.assertLess(ratio, 2.2)

    def test_regtest_difficulty_never_retargets(self):
        """pow_no_retargeting: bits stay at pow_limit_bits past the
        retarget boundary — simulated blocks can't meet target spacing,
        so retargeting would ratchet difficulty up 4x per interval and
        long test chains would become unmineable (like Bitcoin regtest,
        which disables retargeting for the same reason)."""
        c = chain()
        key = WalletKey(4)
        mine(c, key, c.params.pow_interval + 10)
        for e in c.active[-5:]:
            self.assertEqual(e.header.bits, c.params.pow_limit_bits)


class TestScripts(unittest.TestCase):
    def setUp(self):
        self.chain = chain()
        self.key = WalletKey(50)
        mine(self.chain, self.key, 105)
        self.mempool = Mempool(self.chain)

    def _coin(self):
        for (txid, n), c in self.chain.utxo.items():
            if (c.txout.script_pubkey == self.key.script_p2wpkh
                    and self.chain.height - c.height >= 100):
                return txid, n, c
        raise AssertionError("no mature coin")

    def _pay(self, spk, value):
        txid, n, c = self._coin()
        tx = Transaction(version=2,
                         vin=[TxIn(prevout=OutPoint(txid, n))],
                         vout=[TxOut(value, spk),
                               TxOut(c.txout.value - value - 500,
                                     self.key.script_p2wpkh)],
                         locktime=0)
        code = script.script_p2pkh(self.key.pubkey_hash)
        sighash = tx.signature_hash_v0(code, 0, c.txout.value, 1)
        sig = crypto.ecdsa_sign_der(sighash, self.key.priv) + b"\x01"
        tx.vin[0].witness = [sig, self.key.pubkey]
        self.mempool.accept(tx)
        return tx

    def test_p2sh_multisig_2of3(self):
        """2-of-3 P2SH multisig: fund, then spend with two signatures."""
        keys = [WalletKey(i) for i in (101, 102, 103)]
        redeem = script.script_multisig(2, [k.pubkey for k in keys])
        spk = script.script_p2sh(hash160(redeem))
        fund = self._pay(spk, 20 * constants.COIN)
        mine(self.chain, self.key, 1)
        self.mempool.remove_for_block(self.chain.get_block(
            self.chain.tip.hash))

        spend = Transaction(
            version=2,
            vin=[TxIn(prevout=OutPoint(fund.txid(), 0))],
            vout=[TxOut(20 * constants.COIN - 1000,
                        self.key.script_p2wpkh)],
            locktime=0)
        sighash = spend.signature_hash(redeem, 0, 1)
        sig1 = crypto.ecdsa_sign_der(sighash, keys[0].priv) + b"\x01"
        sig2 = crypto.ecdsa_sign_der(sighash, keys[1].priv) + b"\x01"
        # P2SH multisig scriptSig: OP_0 <sig1> <sig2> <redeem>
        spend.vin[0].script_sig = (
            script.push_data(b"") + script.push_data(sig1)
            + script.push_data(sig2) + script.push_data(redeem))
        fee = self.mempool.accept(spend)
        self.assertEqual(fee, 1000)

    def test_p2sh_multisig_wrong_sigs_rejected(self):
        keys = [WalletKey(i) for i in (201, 202, 203)]
        redeem = script.script_multisig(2, [k.pubkey for k in keys])
        spk = script.script_p2sh(hash160(redeem))
        fund = self._pay(spk, 20 * constants.COIN)
        mine(self.chain, self.key, 1)
        self.mempool.remove_for_block(
            self.chain.get_block(self.chain.tip.hash))

        spend = Transaction(
            version=2,
            vin=[TxIn(prevout=OutPoint(fund.txid(), 0))],
            vout=[TxOut(20 * constants.COIN - 1000,
                        self.key.script_p2wpkh)],
            locktime=0)
        sighash = spend.signature_hash(redeem, 0, 1)
        # only ONE valid signature for a 2-of-3
        sig1 = crypto.ecdsa_sign_der(sighash, keys[0].priv) + b"\x01"
        spend.vin[0].script_sig = (
            script.push_data(b"") + script.push_data(sig1)
            + script.push_data(b"") + script.push_data(redeem))
        from alpha.mempool import MempoolError
        with self.assertRaises(MempoolError):
            self.mempool.accept(spend)


class TestSupplyInvariant(unittest.TestCase):
    def test_cannot_create_money(self):
        """A block paying more than subsidy+fees must be rejected."""
        c = chain()
        key = WalletKey(9)
        b = miner.create_block_template(c, None, key.script_p2wpkh)
        # inflate the coinbase reward by 1 alphasat
        b.txs[0].vout[0].value += 1
        b.compute_merkle()
        assert miner.mine_block(b, c.params.pow_limit_bits)
        from alpha.blockchain import ChainError
        with self.assertRaises(ChainError):
            c.add_block(b)

    def test_nonexistent_input_rejected(self):
        c = chain()
        mempool = Mempool(c)
        tx = Transaction(
            version=2,
            vin=[TxIn(prevout=OutPoint(b"\x11" * 32, 0))],
            vout=[TxOut(1000, b"\x6a")],
            locktime=0)
        from alpha.mempool import MempoolError
        with self.assertRaises(MempoolError):
            mempool.accept(tx)


class TestMempoolCap(unittest.TestCase):
    def setUp(self):
        self.chain = chain()
        self.key = WalletKey(70)
        mine(self.chain, self.key, 260)

    def _coins(self, n):
        out = []
        for (txid, o), c in self.chain.utxo.items():
            if (c.txout.script_pubkey == self.key.script_p2wpkh
                    and self.chain.height - c.height >= 100):
                out.append((txid, o, c.txout.value))
                if len(out) == n:
                    break
        return out

    def _spend(self, txid, o, value, fee):
        tx = Transaction(version=2,
                         vin=[TxIn(prevout=OutPoint(txid, o))],
                         vout=[TxOut(value - fee,
                                     self.key.script_p2wpkh)],
                         locktime=0)
        code = script.script_p2pkh(self.key.pubkey_hash)
        sighash = tx.signature_hash_v0(code, 0, value, 1)
        sig = crypto.ecdsa_sign_der(sighash, self.key.priv) + b"\x01"
        tx.vin[0].witness = [sig, self.key.pubkey]
        return tx

    def test_evicts_lowest_feerate_then_rejects_worse(self):
        from alpha.mempool import MempoolError
        mp = Mempool(self.chain, max_entries=3)
        coins = self._coins(5)
        fees = [1000, 2000, 4000, 8000, 16000]
        txs = [self._spend(*c, fee=f) for c, f in zip(coins, fees)]
        for tx in txs[:3]:
            mp.accept(tx)
        self.assertEqual(len(mp.txs), 3)
        # higher-feerate newcomer evicts the lowest resident
        mp.accept(txs[3])
        self.assertNotIn(txs[0].txid(), mp.txs)
        self.assertIn(txs[3].txid(), mp.txs)
        # a newcomer worse than every resident is rejected when full
        with self.assertRaises(MempoolError):
            mp.accept(self._spend(*coins[4], fee=500))
        # best newcomer still gets in, evicting next-worst
        mp.accept(txs[4])
        self.assertNotIn(txs[1].txid(), mp.txs)
        self.assertEqual(len(mp.txs), 3)

    def test_ancestor_limit_rejects_26_deep_chain(self):
        """Package policy: >25 unconfirmed ancestors is refused."""
        from alpha.mempool import MempoolError
        mp = Mempool(self.chain)
        txid, o, val = self._coins(1)[0]
        prev_txid, prev_o, prev_val = txid, o, val
        depth = 0
        try:
            for _ in range(30):
                tx = self._spend(prev_txid, prev_o, prev_val, 500)
                mp.accept(tx)
                depth += 1
                prev_txid, prev_o = tx.txid(), 0
                prev_val = tx.vout[0].value
        except MempoolError as e:
            self.assertIn("ancestors", str(e))
        self.assertEqual(depth, 25)

    def test_descendant_limit_rejects_26th_child(self):
        """A parent may have at most 25 unconfirmed descendants."""
        from alpha.mempool import MempoolError
        mp = Mempool(self.chain)
        txid, o, val = self._coins(1)[0]
        # parent tx with 30 small outputs back to our key
        parent = Transaction(
            version=2,
            vin=[TxIn(prevout=OutPoint(txid, o))],
            vout=[TxOut(10_000, self.key.script_p2wpkh) for _ in range(30)]
                  + [TxOut(val - 300_000, self.key.script_p2wpkh)],
            locktime=0)
        code = script.script_p2pkh(self.key.pubkey_hash)
        sighash = parent.signature_hash_v0(code, 0, val, 1)
        sig = crypto.ecdsa_sign_der(sighash, self.key.priv) + b"\x01"
        parent.vin[0].witness = [sig, self.key.pubkey]
        mp.accept(parent)
        ptxid = parent.txid()
        accepted = 0
        for i in range(30):
            child = Transaction(
                version=2,
                vin=[TxIn(prevout=OutPoint(ptxid, i))],
                vout=[TxOut(9_000, self.key.script_p2wpkh)],
                locktime=0)
            sighash = child.signature_hash_v0(code, 0, 10_000, 1)
            sig = crypto.ecdsa_sign_der(sighash, self.key.priv) + b"\x01"
            child.vin[0].witness = [sig, self.key.pubkey]
            try:
                mp.accept(child)
                accepted += 1
            except MempoolError as e:
                self.assertIn("descendants", str(e))
                break
        self.assertEqual(accepted, 25)

    def test_cannot_evict_ancestor_of_newcomer(self):
        """A chain of dependent spends filling the mempool must reject
        the next dependent tx rather than orphan it."""
        from alpha.mempool import MempoolError
        mp = Mempool(self.chain, max_entries=3)
        txid, o, val = self._coins(1)[0]
        prev_txid, prev_o, prev_val = txid, o, val
        for fee in (1000, 2000, 4000):
            tx = self._spend(prev_txid, prev_o, prev_val, fee)
            mp.accept(tx)
            prev_txid, prev_o = tx.txid(), 0
            prev_val = tx.vout[0].value
        # next tx in the chain would need its parent evicted — refuse
        with self.assertRaises(MempoolError):
            mp.accept(self._spend(prev_txid, prev_o, prev_val, 8000))

    def test_accepts_standard_tx_above_old_101k_weight(self):
        """Hybrid sends exceed 101k WU; standardness is MAX_TX_WEIGHT."""
        from unittest.mock import patch
        from alpha.mempool import MempoolError
        mp = Mempool(self.chain)
        tx = self._spend(*self._coins(1)[0], fee=1000)
        with patch.object(Transaction, "weight", return_value=150_000):
            mp.accept(tx)
        self.assertIn(tx.txid(), mp.txs)
        big = self._spend(*self._coins(2)[1], fee=1000)
        with patch.object(Transaction, "weight",
                          return_value=constants.MAX_TX_WEIGHT + 1):
            with self.assertRaises(MempoolError) as ctx:
                mp.accept(big)
        self.assertIn("too large", str(ctx.exception))


class TestWalletLargeSend(unittest.TestCase):
    def test_weight_cap_builds_a_partial_payment(self):
        c = chain()
        wallet = Wallet(constants.REGTEST)
        key = wallet.new_key()
        mine(c, key, 120)
        addr = wallet.new_address("bech32")
        dest = Wallet(constants.REGTEST).new_address("bech32")
        full = wallet.create_transaction(c, [(dest, 10 * constants.COIN)], 1)
        self.assertEqual(full.vout[0].value, 10 * constants.COIN)
        partial = wallet.create_transaction(
            c, [(dest, 200 * constants.COIN)], 1,
            max_weight=800, allow_partial=True)
        self.assertLess(partial.vout[0].value, 200 * constants.COIN)
        self.assertGreater(partial.vout[0].value, 0)
        txs = wallet.create_send_transactions(
            c, dest, 80 * constants.COIN, 1)
        paid = 0
        dest_spk = script.script_for_address(dest, constants.REGTEST)
        for tx in txs:
            paid += sum(o.value for o in tx.vout if o.script_pubkey == dest_spk)
            self.assertLessEqual(tx.weight(), constants.MAX_TX_WEIGHT)
        self.assertEqual(paid, 80 * constants.COIN)
        self.assertTrue(addr)


if __name__ == "__main__":
    unittest.main()
