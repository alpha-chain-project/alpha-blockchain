package network.alphacoin.app.crypto

import network.alphacoin.app.crypto.Hashes.sha256
import network.alphacoin.app.crypto.Hashes.sha256d
import network.alphacoin.app.crypto.Secp256k1.b2n
import network.alphacoin.app.crypto.Secp256k1.compactSign
import network.alphacoin.app.crypto.Secp256k1.n2b
import network.alphacoin.app.crypto.Secp256k1.privToPub
import java.math.BigInteger

/** Hybrid (BIP86 taproot + ML-DSA-65) wallet — port of mobile/src/pqwallet.js. */
object Hybrid {

    data class Keys(
        val taprootPriv: BigInteger,
        val taprootPub: ByteArray,
        val pqSeed: ByteArray,
        val pqPk: ByteArray,
        val hybrid: String,
    ) {
        /** 32-byte hybrid output commitment = sha256d("ALPHAPQ1"||0x20||secpPub||pqPk). */
        val commit: ByteArray = sha256d(
            "ALPHAPQ1".toByteArray(Charsets.UTF_8) + byteArrayOf(0x20) + taprootPub + pqPk
        )

        /** scriptPubKey for hybrid UTXOs: OP_2 <32-byte commit> (0x52 0x20 …). */
        val spk: ByteArray = byteArrayOf(0x52, 0x20) + commit

        private var pq: MlDsa.KeyPair? = null
        private fun pqKey(): MlDsa.KeyPair = pq ?: MlDsa.keygen(pqSeed).also { pq = it }

        /** witness-v2 style signature blob: compactSchnorr(64) || ML-DSA sig(3309). */
        fun sign(msg32: ByteArray): ByteArray =
            compactSign(msg32, taprootPriv) + pqKey().sign(msg32)
    }

    fun derive(seed: ByteArray): Keys {
        val node = Hd.hybridNode(seed)
        val secpPub = privToPub(node.priv, true)
        val pqSeed = sha256("ALPHA-MLDSA-65-v1".toByteArray(Charsets.UTF_8) + seed)
        val pq = MlDsa.keygen(pqSeed)
        val commit = sha256d(
            "ALPHAPQ1".toByteArray(Charsets.UTF_8) + byteArrayOf(0x20) + secpPub + pq.pk
        )
        return Keys(
            taprootPriv = node.priv,
            taprootPub = secpPub,
            pqSeed = pqSeed,
            pqPk = pq.pk,
            hybrid = Bech32.hybridAddress(commit),
        )
    }

    // ---- sighash (TapSighash tagged hash, same as pqwallet.js sighashV1) ----

    private fun tagged(tag: String, msg: ByteArray): ByteArray {
        val th = sha256(tag.toByteArray(Charsets.UTF_8))
        return sha256(th + th + msg)
    }

    private fun u32(n: Long): ByteArray =
        byteArrayOf((n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(),
            ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())

    private fun u64(n: Long): ByteArray {
        val o = ByteArray(8)
        var v = n
        for (i in 0 until 8) { o[i] = (v and 0xff).toByte(); v = v shr 8 }
        return o
    }

    private fun varint(n: Int): ByteArray = when {
        n < 0xfd -> byteArrayOf(n.toByte())
        n <= 0xffff -> byteArrayOf(0xfd.toByte(), (n and 0xff).toByte(), ((n shr 8) and 0xff).toByte())
        else -> byteArrayOf(0xfe.toByte(), (n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(),
            ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())
    }

    private fun cat(vararg parts: ByteArray): ByteArray {
        val n = parts.sumOf { it.size }
        val o = ByteArray(n)
        var i = 0
        for (p in parts) { System.arraycopy(p, 0, o, i, p.size); i += p.size }
        return o
    }

    data class In(
        val txid: ByteArray,   // internal byte order (reversed on wire)
        val vout: Int,
        val amount: Long,      // sats
        val spk: ByteArray,
        val seq: Long = 0xfffffffd,
    )

    data class Out(val value: Long, var spk: ByteArray)

    fun sighashV1(ins: List<In>, locktime: Long, outs: List<Out>, idx: Int): ByteArray {
        val prev = cat(*ins.map { cat(it.txid.reversedArray(), u32(it.vout.toLong())) }.toTypedArray())
        val amts = cat(*ins.map { u64(it.amount) }.toTypedArray())
        val spks = cat(*ins.map { cat(varint(it.spk.size), it.spk) }.toTypedArray())
        val seqs = cat(*ins.map { u32(it.seq) }.toTypedArray())
        val outb = cat(*outs.map { cat(u64(it.value), varint(it.spk.size), it.spk) }.toTypedArray())
        val m = cat(
            byteArrayOf(0x01),
            byteArrayOf(2, 0, 0, 0),
            u32(locktime),
            sha256(prev), sha256(amts), sha256(spks), sha256(seqs), sha256(outb),
            byteArrayOf(0),
            u32(idx.toLong()),
        )
        return tagged("TapSighash", cat(byteArrayOf(0), m))
    }

    private fun push(d: ByteArray): ByteArray = when {
        d.size < 76 -> byteArrayOf(d.size.toByte()) + d
        d.size < 256 -> byteArrayOf(0x4c, d.size.toByte()) + d
        else -> byteArrayOf(0x4d, (d.size and 0xff).toByte(), ((d.size shr 8) and 0xff).toByte()) + d
    }

    /** Serialize the hybrid spend tx (version 2, marker/flag, one witness item
     *  per input: [sig3373, keys1985]). Port of signHybridTx. */
    fun signTx(keys: Keys, ins: List<In>, locktime: Long, outs: List<Out>): ByteArray {
        val wit = ins.mapIndexed { i, _ ->
            val sigh = sighashV1(ins, locktime, outs, i)
            keys.sign(sigh) to (keys.taprootPub + keys.pqPk)
        }
        val b = mutableListOf<Byte>()
        fun add(arr: ByteArray) { b.addAll(arr.toList()) }
        add(byteArrayOf(2, 0, 0, 0, 0, 1))
        add(varint(ins.size))
        for (x in ins) {
            add(x.txid.reversedArray())
            add(u32(x.vout.toLong()))
            add(byteArrayOf(0))
            add(u32(x.seq))
        }
        add(varint(outs.size))
        for (o in outs) {
            add(u64(o.value))
            add(varint(o.spk.size))
            add(o.spk)
        }
        for (w in wit) {
            add(byteArrayOf(2))
            add(push(w.first))
            add(push(w.second))
        }
        add(u32(locktime))
        return b.toByteArray()
    }
}
