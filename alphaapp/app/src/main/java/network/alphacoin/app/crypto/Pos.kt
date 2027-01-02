package network.alphacoin.app.crypto

import network.alphacoin.app.crypto.Hashes.sha256d
import network.alphacoin.app.crypto.Secp256k1.ecdsaSign
import network.alphacoin.app.crypto.Secp256k1.privToPub
import java.math.BigInteger

/** PoS finality layer — client-side bond payloads and delegator reward
 *  claims. Byte-compatible with alpha/pos.py and website wallet-core.js. */
object Pos {
    private val MAGIC = byteArrayOf(0x50, 0x4f, 0x53)          // "POS"
    private const val VERSION: Byte = 1
    private const val OP_BOND: Byte = 0x02
    private const val OP_CLAIMD: Byte = 0x06
    private const val OP_CLTV: Byte = 0xb1.toByte()

    // mainnet network_magic 0xD9B4BEF9 as u32 LE (alpha/constants.py)
    private val NET_MAGIC_LE = byteArrayOf(0xf9.toByte(), 0xbe.toByte(), 0xb4.toByte(), 0xd9.toByte())
    private val CLAIMD_DOMAIN = "ALPHA-POS-CLAIMD-v1".toByteArray(Charsets.US_ASCII) + byteArrayOf(0)

    private fun u32le(n: Long) = byteArrayOf(
        (n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(),
        ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())

    private fun u64le(n: Long): ByteArray {
        val o = ByteArray(8); var v = n
        for (i in 0 until 8) { o[i] = (v and 0xff).toByte(); v = v shr 8 }
        return o
    }

    /** CScriptNum minimal encoding for positive heights (matches
     *  utils.encode_script_num for v >= 0). */
    private fun scriptNum(v: Long): ByteArray {
        if (v == 0L) return ByteArray(0)
        val out = ArrayList<Byte>()
        var x = v
        while (x > 0) { out.add((x and 0xff).toByte()); x = x shr 8 }
        if ((out.last().toInt() and 0x80) != 0) out.add(0)
        return out.toByteArray()
    }

    /** Bare-CLTV consensus bond output: `<unlock> CLTV` — anyone-can-spend
     *  after unlock; consensus restricts proceeds to the owner. */
    fun posbondSpk(unlockHeight: Long): ByteArray =
        Tx.pushData(scriptNum(unlockHeight)) + byteArrayOf(OP_CLTV)

    /** OP_BOND payload: "POS"|1|0x02|unlock u32 LE|owner pkh(20)|delegate(33)? */
    fun encodeBond(unlockHeight: Long, ownerPkh: ByteArray, delegatePub: ByteArray? = null): ByteArray {
        require(ownerPkh.size == 20) { "owner pkh must be 20 bytes" }
        if (delegatePub != null) require(delegatePub.size == 33) { "delegate pub must be 33 bytes" }
        var body = u32le(unlockHeight) + ownerPkh
        if (delegatePub != null) body += delegatePub
        return MAGIC + byteArrayOf(VERSION, OP_BOND) + body
    }

    fun claimdDigest(pub: ByteArray, amountSats: Long, pkh: ByteArray): ByteArray =
        sha256d(Tx.cat(CLAIMD_DOMAIN, NET_MAGIC_LE, pub, u64le(amountSats), pkh))

    /** OP_CLAIMD payload signed by the bond owner's key:
     *  "POS"|1|0x06|pub33|amount u64 LE|claimant pkh20|siglen|sig DER */
    fun encodeClaimd(priv: BigInteger, amountSats: Long, claimantPkh: ByteArray): ByteArray {
        val pub = privToPub(priv, true)
        val sig = ecdsaSign(claimdDigest(pub, amountSats, claimantPkh), priv)
        return MAGIC + byteArrayOf(VERSION, OP_CLAIMD) + pub + u64le(amountSats) +
            claimantPkh + byteArrayOf(sig.size.toByte()) + sig
    }

    /** The /api/pos validators list stores pubkeys display-reversed
     *  (hash_to_hex); reverse hex back to wire order. */
    fun validatorPubFromHex(hexReversed: String): ByteArray {
        val raw = Tx.unhex(hexReversed.trim())
        require(raw.size == 33) { "validator pubkey must be 33 bytes" }
        return raw.reversedArray()
    }
}
