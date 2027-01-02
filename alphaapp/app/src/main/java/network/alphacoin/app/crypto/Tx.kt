package network.alphacoin.app.crypto

import network.alphacoin.app.crypto.Base58.addrToPkh
import network.alphacoin.app.crypto.Base58.p2pkhAddress
import network.alphacoin.app.crypto.Hashes.hash160
import network.alphacoin.app.crypto.Hashes.sha256d
import network.alphacoin.app.crypto.Secp256k1.N
import network.alphacoin.app.crypto.Secp256k1.b2n
import network.alphacoin.app.crypto.Secp256k1.ecdsaSign
import network.alphacoin.app.crypto.Secp256k1.privToPub
import java.math.BigInteger

/** Transaction building — ports of alphacrypto.js (legacy, segwit, hybrid,
 *  miner-lock scripts) and pqwallet.js (hybrid sends). */
object Tx {

    // ---------- varint / push ----------
    fun varint(n: Int): ByteArray = when {
        n < 0xfd -> byteArrayOf(n.toByte())
        n <= 0xffff -> byteArrayOf(0xfd.toByte(), (n and 0xff).toByte(), ((n shr 8) and 0xff).toByte())
        else -> byteArrayOf(0xfe.toByte(), (n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(),
            ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())
    }

    fun pushData(d: ByteArray): ByteArray = when {
        d.size < 76 -> byteArrayOf(d.size.toByte()) + d
        d.size < 256 -> byteArrayOf(0x4c, d.size.toByte()) + d
        else -> byteArrayOf(0x4d, (d.size and 0xff).toByte(), ((d.size shr 8) and 0xff).toByte()) + d
    }

    fun push(d: ByteArray): ByteArray = varint(d.size) + d

    fun cat(vararg parts: ByteArray): ByteArray {
        val n = parts.sumOf { it.size }
        val o = ByteArray(n)
        var i = 0
        for (p in parts) { System.arraycopy(p, 0, o, i, p.size); i += p.size }
        return o
    }

    fun hex(b: ByteArray): String = b.joinToString("") { "%02x".format(it) }
    fun unhex(s: String): ByteArray {
        val t = s.trim()
        require(t.length % 2 == 0) { "odd hex" }
        return ByteArray(t.length / 2) { i -> t.substring(i * 2, i * 2 + 2).toInt(16).toByte() }
    }

    fun spkP2pkh(pkh: ByteArray) = byteArrayOf(0x76.toByte(), 0xa9.toByte(), 0x14) + pkh + byteArrayOf(0x88.toByte(), 0xac.toByte())
    fun spkP2wpkh(pkh: ByteArray) = byteArrayOf(0x00, 0x14) + pkh
    fun spkOpReturn(data: ByteArray) = byteArrayOf(0x6a) + pushData(data)

    // ---------- miner lock scripts ----------
    data class MinerLock(val unlock: Long, val owner: ByteArray, val custody: Boolean, val quantum: Boolean, val script: ByteArray)

    fun parseMinerLock(hexStr: String?): MinerLock? {
        val h = hexStr?.lowercase() ?: return null
        if (h.length < 20) return null
        val b = unhex(h)
        var i = 0
        fun readPush(): ByteArray? {
            if (i >= b.size) return null
            val n = b[i++].toInt() and 0xff
            if (n < 1 || n > 75 || i + n > b.size) return null
            val d = b.copyOfRange(i, i + n); i += n; return d
        }
        val unlockBytes = readPush() ?: return null
        if (b.getOrNull(i++) != 0xb1.toByte() || b.getOrNull(i++) != 0x75.toByte()) return null
        val marker = readPush() ?: return null
        if (b.getOrNull(i++) != 0x75.toByte()) return null
        val tag = String(marker, Charsets.US_ASCII)
        if (tag != "MLOC" && tag != "MPOL") return null
        var unlock = 0L
        for (k in unlockBytes.size - 1 downTo 0) unlock = (unlock shl 8) or (unlockBytes[k].toLong() and 0xff)
        if (unlockBytes.isNotEmpty() && (unlockBytes.last().toInt() and 0x80) != 0) return null
        if (i == b.size - 33 && b.getOrNull(i) == 32.toByte()) {
            return MinerLock(unlock, b.copyOfRange(i + 1, b.size), tag == "MPOL", true, b)
        }
        if (b.getOrNull(i++) != 0x76.toByte() || b.getOrNull(i++) != 0xa9.toByte()) return null
        val owner = readPush() ?: return null
        if (owner.size != 20 || b.getOrNull(i++) != 0x88.toByte() || b.getOrNull(i++) != 0xac.toByte() || i != b.size) return null
        return MinerLock(unlock, owner, tag == "MPOL", false, b)
    }

    fun lockScriptFor(unlock: Long, owner: ByteArray, custody: Boolean): ByteArray {
        val n = mutableListOf<Byte>()
        var v = unlock
        while (v > 0) { n.add((v and 0xff).toByte()); v = v shr 8 }
        if (n.isEmpty()) n.add(0)
        if ((n.last().toInt() and 0x80) != 0) n.add(0)
        val marker = if (custody) byteArrayOf(77, 80, 79, 76) else byteArrayOf(77, 76, 79, 67) // MPOL / MLOC
        val out = mutableListOf<Byte>()
        out.add(n.size.toByte()); out.addAll(n)
        out.add(0xb1.toByte()); out.add(0x75.toByte())
        out.add(marker.size.toByte()); out.addAll(marker.toList()); out.add(0x75.toByte())
        if (owner.size == 32) {
            out.add(32); out.addAll(owner.toList())
        } else {
            out.add(0x76.toByte()); out.add(0xa9.toByte()); out.add(20)
            out.addAll(owner.toList()); out.add(0x88.toByte()); out.add(0xac.toByte())
        }
        return out.toByteArray()
    }

    fun payoutOwner(spk: ByteArray?): ByteArray? {
        if (spk == null || spk.isEmpty()) return null
        if (spk.size == 22 && spk[0] == 0.toByte() && spk[1] == 0x14.toByte()) return spk.copyOfRange(2, 22)
        if (spk.size == 34 && spk[0] == 0x52.toByte() && spk[1] == 0x20.toByte()) return spk.copyOfRange(2, 34)
        if (spk.size == 25 && spk[0] == 0x76.toByte() && spk[1] == 0xa9.toByte() && spk[2] == 20.toByte() &&
            spk[23] == 0x88.toByte() && spk[24] == 0xac.toByte()) return spk.copyOfRange(3, 23)
        return null
    }

    // ---------- legacy P2PKH send ----------
    data class Utxo(
        val txid: String, val vout: Int, val amount: Double,
        val height: Int = 0, val coinbase: Boolean = false,
        val scriptPubKey: String = "",
    ) {
        val sats: Long get() = Math.round(amount * 1e8)
    }

    data class LegacyIn(val txid: ByteArray, val vout: Int, val scriptSig: ByteArray = ByteArray(0), val seq: Long = 0xffffffffL)
    data class TxOut(val value: Long, var spk: ByteArray)

    private fun u32(n: Long) = byteArrayOf((n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(),
        ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())
    private fun u64(n: Long): ByteArray {
        val o = ByteArray(8); var v = n
        for (i in 0 until 8) { o[i] = (v and 0xff).toByte(); v = v shr 8 }
        return o
    }

    fun serTxLegacy(ins: List<LegacyIn>, outs: List<TxOut>): ByteArray {
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0)); add(varint(ins.size))
        for (x in ins) {
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            add(varint(x.scriptSig.size)); add(x.scriptSig)
            add(u32(x.seq))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        add(u32(0))
        return b.toByteArray()
    }

    /** Legacy P2PKH spend: pick largest-first UTXOs paying our p2pkh spk.
     *  destSpk can be any output script (p2pkh, p2wpkh, hybrid…). */
    fun buildP2pkhSend(utxos: List<Utxo>, priv: BigInteger, pub: ByteArray,
                       destSpk: ByteArray, sats: Long, feeSats: Long = 1000): String {
        val myspk = hex(spkP2pkh(hash160(pub)))
        val mine = utxos.filter { it.scriptPubKey.equals(myspk, true) }.sortedByDescending { it.amount }
        val ins = mutableListOf<Pair<Utxo, ByteArray>>()
        var sum = 0L
        for (u in mine) {
            ins.add(u to unhex(u.txid))
            sum += u.sats
            if (sum >= sats + feeSats) break
        }
        require(sum >= sats + feeSats) { "insufficient mature funds" }
        val txins = ins.map { (u, txid) -> LegacyIn(txid, u.vout) }
        val outs = mutableListOf<TxOut>()
        outs.add(TxOut(sats, destSpk))
        val change = sum - sats - feeSats
        if (change > 0) outs.add(TxOut(change, spkP2pkh(hash160(pub))))
        // sign each input
        val signed = txins.mapIndexed { i, x ->
            val sighash = sha256d(serTxForSig(txins, outs, i, spkP2pkh(hash160(pub))))
            val sig = ecdsaSign(sighash, priv) + byteArrayOf(1)
            x.copy(scriptSig = push(sig) + push(pub))
        }
        return hex(serTxLegacy(signed, outs))
    }

    private fun serTxForSig(ins: List<LegacyIn>, outs: List<TxOut>, sighashIdx: Int, spk: ByteArray): ByteArray {
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0)); add(varint(ins.size))
        for (i in ins.indices) {
            val x = ins[i]
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            val ss = if (i == sighashIdx) spk else ByteArray(0)
            add(varint(ss.size)); add(ss)
            add(u32(0xffffffffL))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        add(u32(0)); add(byteArrayOf(1, 0, 0, 0))
        return b.toByteArray()
    }

    // ---------- segwit (BIP143) sends ----------
    data class WitIn(
        val txid: ByteArray, val vout: Int, val amount: Long,
        val sc: ByteArray, val seq: Long = 0xfffffffd,
        val lockSpk: ByteArray? = null,
    )

    private fun outPointSer(txid: ByteArray, vout: Int) = txid.reversedArray() + u32(vout.toLong())
    private fun outSer(o: TxOut) = u64(o.value) + varint(o.spk.size) + o.spk

    private fun bip143Preimage(ins: List<WitIn>, outs: List<TxOut>, idx: Int, locktime: Long): ByteArray {
        val hp = sha256d(cat(*ins.map { outPointSer(it.txid, it.vout) }.toTypedArray()))
        val hs = sha256d(cat(*ins.map { u32(it.seq) }.toTypedArray()))
        val ho = sha256d(cat(*outs.map { outSer(it) }.toTypedArray()))
        val x = ins[idx]
        val sc = cat(varint(x.sc.size), x.sc)
        return cat(
            byteArrayOf(2, 0, 0, 0), hp, hs, outPointSer(x.txid, x.vout), sc,
            u64(x.amount), u32(x.seq), ho, u32(locktime), byteArrayOf(1, 0, 0, 0),
        )
    }

    private fun legacyLockSighash(ins: List<WitIn>, outs: List<TxOut>, idx: Int, locktime: Long): ByteArray {
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0)); add(varint(ins.size))
        for (i in ins.indices) {
            val x = ins[i]
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            val ss = if (i == idx && x.lockSpk != null) x.lockSpk else ByteArray(0)
            add(varint(ss.size)); add(ss)
            add(u32(x.seq))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        add(u32(locktime)); add(byteArrayOf(1, 0, 0, 0))
        return sha256d(b.toByteArray())
    }

    private fun serTxWit(ins: List<WitIn>, outs: List<TxOut>, locktime: Long,
                         sigs: List<ByteArray>, pubs: List<ByteArray>): ByteArray {
        val wit = sigs.isNotEmpty()
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0))
        if (wit) add(byteArrayOf(0, 1))
        add(varint(ins.size))
        for (x in ins) {
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            add(varint(0))
            add(u32(x.seq))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        if (wit) for (i in ins.indices) {
            if (sigs[i].isNotEmpty()) { add(byteArrayOf(2)); add(push(sigs[i])); add(push(pubs[i])) }
            else add(byteArrayOf(0))
        }
        add(u32(locktime))
        return b.toByteArray()
    }

    private fun signSegwit(picked: List<Utxo>, lockByTxid: Map<String, MinerLock>,
                           outs: List<TxOut>, priv: BigInteger, pub: ByteArray,
                           sc: ByteArray): String {
        val locktime = picked.mapNotNull { lockByTxid[it.txid + ":" + it.vout]?.unlock }.maxOrNull() ?: 0L
        val txins = picked.map { u ->
            val lock = lockByTxid[u.txid + ":" + u.vout]
            WitIn(unhex(u.txid), u.vout, u.sats, sc,
                seq = if (lock != null) 0xfffffffeL else 0xfffffffdL,
                lockSpk = lock?.script)
        }
        val sigs = mutableListOf<ByteArray>()
        val pubs = mutableListOf<ByteArray>()
        for (i in txins.indices) {
            val sigh = if (txins[i].lockSpk != null)
                legacyLockSighash(txins, outs, i, locktime)
            else
                sha256d(bip143Preimage(txins, outs, i, locktime))
            sigs.add(ecdsaSign(sigh, priv) + byteArrayOf(1))
            pubs.add(pub)
        }
        return hex(serTxWit(txins, outs, locktime, sigs, pubs))
    }

    /** Segwit sends paying destSpk; handles p2wpkh UTXOs and unlocked
     *  quantum=false miner-lock UTXOs owned by our pkh. */
    fun buildSegwitSends(utxos: List<Utxo>, priv: BigInteger, pub: ByteArray,
                         destSpk: ByteArray, sats: Long, tip: Int,
                         feeSats: Long = 1000): List<String> {
        val pkh = hash160(pub)
        val segHex = hex(spkP2wpkh(pkh))
        val sc = spkP2pkh(pkh)
        val mine = utxos.mapNotNull { u ->
            if (u.coinbase && (tip - u.height) < 100) return@mapNotNull null
            val spkHex = u.scriptPubKey.lowercase()
            if (spkHex == segHex) return@mapNotNull u
            val lock = parseMinerLock(spkHex) ?: return@mapNotNull null
            if (!lock.quantum && lock.owner.contentEquals(pkh) && tip >= lock.unlock) {
                u.copy(scriptPubKey = hex(lock.script))
            } else null
        }.sortedByDescending { it.amount }
        val MAX_IN = 350
        val DUST = 546L
        val fee = feeSats
        val pool = ArrayDeque(mine)
        val raws = mutableListOf<String>()
        var remaining = sats
        val lockMap = mutableMapOf<String, MinerLock>()
        for (u in mine) {
            val l = parseMinerLock(u.scriptPubKey) ?: continue
            lockMap[u.txid + ":" + u.vout] = l
        }
        while (remaining > 0) {
            val picked = mutableListOf<Utxo>()
            var sum = 0L
            while (pool.isNotEmpty() && picked.size < MAX_IN && sum < remaining + fee) {
                val u = pool.removeFirst()
                picked.add(u)
                sum += u.sats
            }
            if (picked.isEmpty() || sum <= fee) throw IllegalStateException("insufficient mature funds")
            var pay = remaining
            if (sum < remaining + fee) {
                pay = sum - fee
                if (pay < DUST) throw IllegalStateException("insufficient mature funds")
            }
            var change = sum - pay - fee
            if (change in 1 until DUST) change = 0
            val outs = mutableListOf(TxOut(pay, destSpk))
            if (change > 0) outs.add(TxOut(change, spkP2wpkh(pkh)))
            // re-apply miner-lock wrapping for custody outputs
            if (picked.any { lockMap[it.txid + ":" + it.vout]?.custody == true }) {
                val unlock = tip + 1L + 131400 + 12
                for (o in outs) {
                    if (o.spk.isNotEmpty() && o.spk[0] == 0x6a.toByte()) continue
                    val owner = payoutOwner(o.spk)
                        ?: throw IllegalStateException("locked mining coins can pay only a normal address or a quantum address")
                    val same = owner.contentEquals(pkh)
                    o.spk = lockScriptFor(unlock, owner, same)
                }
            }
            // rebuild picked list with lock scripts resolved
            val resolved = picked.map { u ->
                val l = lockMap[u.txid + ":" + u.vout]
                if (l != null) u.copy(scriptPubKey = hex(l.script)) else u
            }
            raws.add(signSegwit(resolved, lockMap, outs, priv, pub, sc))
            remaining -= pay
        }
        return raws
    }

    // ---------- hybrid sends ----------
    private const val HYBRID_MAX_WEIGHT = 400000
    private const val HYBRID_DUST = 546L

    private fun compactSizeLen(n: Int) = when {
        n < 0xfd -> 1; n <= 0xffff -> 3; n <= 0xffffffff -> 5; else -> 9
    }
    private fun pushLen(n: Int) = if (n < 76) 1 + n else if (n < 256) 2 + n else 3 + n

    private fun hybridTxWeight(nin: Int, outSpks: List<ByteArray>): Int {
        var base = 4 + compactSizeLen(nin) + nin * 41 + compactSizeLen(outSpks.size) + 4
        for (spk in outSpks) base += 8 + compactSizeLen(spk.size) + spk.size
        var wit = 2
        for (i in 0 until nin) wit += 1 + pushLen(3373) + pushLen(1985)
        return base * 3 + (base + wit)
    }

    private fun maxHybridInputs(destSpk: ByteArray, selfSpk: ByteArray): Int {
        var n = 1
        while (hybridTxWeight(n + 1, listOf(destSpk, selfSpk)) <= HYBRID_MAX_WEIGHT) n++
        return n
    }

    data class HybridUtxo(
        val txid: String, val vout: Int, val amount: Double,
        val height: Int, val coinbase: Boolean, val scriptPubKey: String,
        val lockSpk: ByteArray? = null,
        val lock: MinerLock? = null,
    ) {
        val sats: Long get() = Math.round(amount * 1e8)
    }

    /** Port of pqwallet.js buildHybridSends. Returns raw tx hex list. */
    fun buildHybridSends(utxos: List<Utxo>, keys: Hybrid.Keys, destSpk: ByteArray,
                         sats: Long, tip: Int, feeSats: Long = 8000,
                         spent: Set<String> = emptySet()): List<String> {
        val spkHex = hex(keys.spk)
        val mine = utxos.mapNotNull { u ->
            val spkH = u.scriptPubKey.lowercase()
            val skip = spent.contains(u.txid + ":" + u.vout)
            if (u.coinbase && (tip - u.height) < 100) return@mapNotNull null
            if (skip) return@mapNotNull null
            if (spkH == spkHex) {
                HybridUtxo(u.txid, u.vout, u.amount, u.height, u.coinbase, u.scriptPubKey)
            } else {
                val lock = parseMinerLock(spkH) ?: return@mapNotNull null
                if (lock.quantum && lock.owner.contentEquals(keys.commit) && tip >= lock.unlock) {
                    HybridUtxo(u.txid, u.vout, u.amount, u.height, u.coinbase, u.scriptPubKey,
                        lockSpk = lock.script, lock = lock)
                } else null
            }
        }.sortedByDescending { it.amount }
        val fee = feeSats
        val maxIn = maxHybridInputs(destSpk, keys.spk)
        val pool = ArrayDeque(mine)
        val raws = mutableListOf<String>()
        var remaining = sats
        while (remaining > 0) {
            val picked = mutableListOf<HybridUtxo>()
            var sum = 0L
            while (pool.isNotEmpty() && picked.size < maxIn && sum < remaining + fee) {
                picked.add(pool.removeFirst())
                sum += picked.last().sats
            }
            if (picked.isEmpty() || sum <= fee)
                throw IllegalStateException("insufficient mature funds on the quantum address")
            var pay = remaining
            if (sum < remaining + fee) {
                pay = sum - fee
                val left = remaining - pay
                if (left in 1 until HYBRID_DUST) pay = remaining - HYBRID_DUST
                if (pay < HYBRID_DUST) throw IllegalStateException("insufficient mature funds on the quantum address")
            }
            var change = sum - pay - fee
            if (change in 1 until HYBRID_DUST) change = 0
            val outs = mutableListOf(Hybrid.Out(pay, destSpk))
            if (change > 0) outs.add(Hybrid.Out(change, keys.spk))
            val locktime = picked.mapNotNull { it.lock?.unlock }.maxOrNull() ?: 0L
            if (picked.any { it.lock?.custody == true }) {
                val unlock = tip + 1L + 131400 + 12
                for (o in outs) {
                    if (o.spk.isNotEmpty() && o.spk[0] == 0x6a.toByte()) continue
                    val owner = payoutOwner(o.spk)
                        ?: throw IllegalStateException("locked mining coins can pay only a quantum address or a normal address")
                    val same = owner.size == 32 && owner.contentEquals(keys.commit)
                    o.spk = lockScriptFor(unlock, owner, same)
                }
            }
            val ins = picked.map { x ->
                Hybrid.In(unhex(x.txid), x.vout, x.sats, x.lockSpk ?: keys.spk,
                    seq = if (x.lockSpk != null) 0xfffffffeL else 0xfffffffdL)
            }
            raws.add(hex(Hybrid.signTx(keys, ins, locktime, outs)))
            remaining -= pay
        }
        return raws
    }

    fun buildHybridSend(utxos: List<Utxo>, keys: Hybrid.Keys, destSpk: ByteArray,
                        sats: Long, tip: Int, feeSats: Long = 8000): String {
        val raws = buildHybridSends(utxos, keys, destSpk, sats, tip, feeSats)
        require(raws.size == 1) { "This send needs more than one transaction. Refresh and send again." }
        return raws[0]
    }

    // ---------- staking ----------
    fun stakeSpk(unlock: Long, pkh: ByteArray): ByteArray {
        val un = mutableListOf<Byte>()
        var u = unlock
        while (u > 0) { un.add((u and 0xff).toByte()); u = u shr 8 }
        return pushData(un.toByteArray()) + byteArrayOf(0xb1.toByte(), 0x75.toByte(),
            0x76.toByte(), 0xa9.toByte(), 0x14) + pkh + byteArrayOf(0x88.toByte(), 0xac.toByte())
    }

    fun encodeStake(unlock: Long, pkh: ByteArray): ByteArray =
        byteArrayOf(0x53, 0x54, 0x4b, 1, 1,
            (unlock and 0xff).toByte(), ((unlock shr 8) and 0xff).toByte(),
            ((unlock shr 16) and 0xff).toByte(), ((unlock shr 24) and 0xff).toByte()) + pkh

    fun buildStakeTx(utxos: List<Utxo>, priv: BigInteger, pub: ByteArray,
                     unlock: Long, sats: Long, feeSats: Long = 1000): String {
        val pkh = hash160(pub)
        val myspk = hex(spkP2pkh(pkh))
        val mine = utxos.filter { it.scriptPubKey.equals(myspk, true) }.sortedByDescending { it.amount }
        val ins = mutableListOf<Pair<Utxo, ByteArray>>()
        var sum = 0L
        for (u in mine) {
            ins.add(u to unhex(u.txid)); sum += u.sats
            if (sum >= sats + feeSats) break
        }
        require(sum >= sats + feeSats) { "insufficient mature funds" }
        val txins = ins.map { (u, txid) -> LegacyIn(txid, u.vout) }
        val outs = mutableListOf(
            TxOut(sats, stakeSpk(unlock, pkh)),
            TxOut(0, spkOpReturn(encodeStake(unlock, pkh))),
        )
        val change = sum - sats - feeSats
        if (change > 0) outs.add(TxOut(change, spkP2pkh(pkh)))
        // JS signs every input with the normal p2pkh scriptCode (legacy sighash)
        val myP2pkh = spkP2pkh(pkh)
        val signed = txins.mapIndexed { i, x ->
            val sighash = sha256d(serTxForSigIdx(txins, outs, i, myP2pkh, 0xffffffffL, 0))
            val sig = ecdsaSign(sighash, priv) + byteArrayOf(1)
            x.copy(scriptSig = push(sig) + push(pub))
        }
        return hex(serTxLegacy(signed, outs))
    }

    /** Spend a matured CLTV stake output (seq=0xfffffffe, locktime=unlock). */
    fun buildUnstakeTx(stakeUtxo: Utxo, priv: BigInteger, pub: ByteArray,
                       unlock: Long, destPkh: ByteArray, feeSats: Long = 1000): String {
        val value = stakeUtxo.sats
        require(value > feeSats) { "stake too small to spend" }
        val ins = listOf(LegacyIn(unhex(stakeUtxo.txid), stakeUtxo.vout))
        val outs = listOf(TxOut(value - feeSats, spkP2pkh(destPkh)))
        val pkh = hash160(pub)
        val lockspk = stakeSpk(unlock, pkh)
        val signed = ins.mapIndexed { i, x ->
            val sighash = sha256d(serTxForSigIdx(ins, outs, i, lockspk, 0xfffffffeL, unlock))
            val sig = ecdsaSign(sighash, priv) + byteArrayOf(1)
            x.copy(scriptSig = push(sig) + push(pub), seq = 0xfffffffeL)
        }
        return hex(serTxLegacyWithLock(signed, outs, unlock))
    }

    private fun serTxForSigIdx(ins: List<LegacyIn>, outs: List<TxOut>, idx: Int,
                                spk: ByteArray, seq: Long, locktime: Long): ByteArray {
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0)); add(varint(ins.size))
        for (i in ins.indices) {
            val x = ins[i]
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            val ss = if (i == idx) spk else ByteArray(0)
            add(varint(ss.size)); add(ss)
            add(u32(seq))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        add(u32(locktime)); add(byteArrayOf(1, 0, 0, 0))
        return b.toByteArray()
    }

    private fun serTxLegacyWithLock(ins: List<LegacyIn>, outs: List<TxOut>, locktime: Long): ByteArray {
        val b = mutableListOf<Byte>()
        fun add(a: ByteArray) { b.addAll(a.toList()) }
        add(byteArrayOf(2, 0, 0, 0)); add(varint(ins.size))
        for (x in ins) {
            add(x.txid.reversedArray()); add(u32(x.vout.toLong()))
            add(varint(x.scriptSig.size)); add(x.scriptSig)
            add(u32(x.seq))
        }
        add(varint(outs.size))
        for (o in outs) { add(u64(o.value)); add(varint(o.spk.size)); add(o.spk) }
        add(u32(locktime))
        return b.toByteArray()
    }

    // ---------- PoS bond (delegation) ----------
    /** Client-side POSBOND tx (port of wallet-core.js delegateStake):
     *  spends p2wpkh UTXOs paying `<unlock> CLTV` bond output + OP_RETURN
     *  bond payload + optional change. Segwit path only — hybrid/quantum
     *  coins are not bondable (same as the website wallet). */
    fun buildPosbondTx(utxos: List<Utxo>, priv: BigInteger, pub: ByteArray,
                       unlock: Long, sats: Long, ownerPkh: ByteArray,
                       delegatePub: ByteArray?, tip: Int,
                       feeSats: Long = 1000): String {
        val pkh = hash160(pub)
        val segHex = hex(spkP2wpkh(pkh))
        val sc = spkP2pkh(pkh)
        val mine = utxos.filter {
            it.scriptPubKey.equals(segHex, true) &&
                !(it.coinbase && (tip - it.height) < 100)
        }.sortedByDescending { it.amount }
        val DUST = 546L
        val fee = feeSats
        val ins = mutableListOf<Utxo>()
        var sum = 0L
        for (u in mine) {
            ins.add(u); sum += u.sats
            if (sum >= sats + fee) break
        }
        require(sum >= sats + fee) { "insufficient segwit funds for bond" }
        var change = sum - sats - fee
        if (change in 1 until DUST) change = 0
        val outs = mutableListOf(
            TxOut(sats, Pos.posbondSpk(unlock)),
            TxOut(0, spkOpReturn(Pos.encodeBond(unlock, ownerPkh, delegatePub))),
        )
        if (change > 0) outs.add(TxOut(change, spkP2wpkh(pkh)))
        val txins = ins.map { WitIn(unhex(it.txid), it.vout, it.sats, sc) }
        val sigs = mutableListOf<ByteArray>()
        val pubs = mutableListOf<ByteArray>()
        for (i in txins.indices) {
            val sigh = sha256d(bip143Preimage(txins, outs, i, 0))
            sigs.add(ecdsaSign(sigh, priv) + byteArrayOf(1))
            pubs.add(pub)
        }
        return hex(serTxWit(txins, outs, 0, sigs, pubs))
    }

    // ---------- address helpers ----------
    fun p2pkhFromBase58(addr: String): ByteArray = addrToPkh(addr)
    fun p2pkhFromAlpha(addr: String): ByteArray {
        val (ver, prog) = Bech32.decode(addr)
        require(ver == 0 && prog.size == 20) { "expected alpha1 segwit address" }
        return prog
    }
    fun destSpkFor(addr: String): ByteArray {
        val s = addr.trim()
        return when {
            s.startsWith("alpha1") -> {
                val (ver, prog) = Bech32.decode(s)
                if (ver == 0) byteArrayOf(0x00, 0x14) + prog
                else byteArrayOf((0x50 + ver).toByte(), 0x20) + prog
            }
            s.startsWith("1") || s.startsWith("3") -> spkP2pkh(Base58.addrToPkh(s))
            else -> throw IllegalArgumentException("unsupported address: $s")
        }
    }
    fun p2pkhAddrFromSpk(spk: ByteArray): String? {
        // only for base58 '1' addresses (version 0)
        return try {
            if (spk.size == 25 && spk[0] == 0x76.toByte() && spk[1] == 0xa9.toByte() &&
                spk[2] == 0x14.toByte() && spk[23] == 0x88.toByte() && spk[24] == 0xac.toByte()) {
                Base58.encodeCheck(byteArrayOf(0) + spk.copyOfRange(3, 23))
            } else null
        } catch (e: Exception) { null }
    }
}
