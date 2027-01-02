package network.alphacoin.app.crypto

import network.alphacoin.app.crypto.Hashes.hash160

/** bech32 (BIP173) + bech32m (BIP350), HRP "alpha". Port of hd.js/pqwallet.js. */
object Bech32 {
    private const val B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    private val B32REV = IntArray(128) { -1 }.also { t ->
        B32.forEachIndexed { i, c -> t[c.code] = i }
    }

    private fun b32pm(v: IntArray): Int {
        var c = 1
        for (d in v) {
            val c0 = c shr 25
            c = ((c and 0x1ffffff) shl 5) xor d
            for (i in 0 until 5) {
                if ((c0 and (1 shl i)) != 0) {
                    c = c xor intArrayOf(0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)[i]
                }
            }
        }
        return c
    }

    private fun hrpExpand(hrp: String): IntArray {
        val h = hrp.toByteArray(Charsets.US_ASCII).map { it.toInt() and 0xff }
        return h.map { it shr 5 }.toIntArray() + intArrayOf(0) + h.map { it and 31 }.toIntArray()
    }

    fun polymod(values: IntArray): Int {
        var chk = 1
        val gen = intArrayOf(0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3)
        for (v in values) {
            val top = chk shr 25
            chk = (chk and 0x1ffffff) shl 5 xor v
            for (i in 0 until 5) {
                if ((top and (1 shl i)) != 0) chk = chk xor gen[i]
            }
        }
        return chk
    }

    private fun convertBits(data: ByteArray, fromBits: Int, toBits: Int, pad: Boolean): IntArray {
        var acc = 0
        var bits = 0
        val ret = mutableListOf<Int>()
        val maxv = (1 shl toBits) - 1
        val max_acc = (1 shl (fromBits + toBits - 1)) - 1
        for (b in data) {
            val v = b.toInt() and 0xff
            if (v shr fromBits != 0) throw IllegalArgumentException("invalid data range")
            acc = ((acc shl fromBits) or v) and max_acc
            bits += fromBits
            while (bits >= toBits) {
                bits -= toBits
                ret.add((acc shr bits) and maxv)
            }
        }
        if (pad && bits > 0) ret.add((acc shl (toBits - bits)) and maxv)
        return ret.toIntArray()
    }

    private fun encode(hrp: String, ver: Int, prog: ByteArray, const: Int): String {
        val data = intArrayOf(ver) + convertBits(prog, 8, 5, true)
        val values = hrpExpand(hrp) + data + IntArray(6)
        val polymod = b32pm(values) xor const
        val checksum = IntArray(6) { i -> (polymod shr (5 * (5 - i))) and 31 }
        val combined = data + checksum
        return "${hrp}1" + combined.joinToString("") { B32[it].toString() }
    }

    /** v0 segwit address (alpha1…) for a 20-byte program. */
    fun segwitV0(hrp: String, prog20: ByteArray): String = encode(hrp, 0, prog20, 1)

    fun hash160ToV0(pubCompressed: ByteArray, hrp: String = "alpha"): String =
        segwitV0(hrp, hash160(pubCompressed))

    /** bech32m v2 for the 32-byte hybrid commitment. */
    fun hybridAddress(commit32: ByteArray, hrp: String = "alpha"): String =
        encode(hrp, 2, commit32, 0x2bc830a3)

    /** Decode alpha1 address → (version, program). */
    fun decode(addr: String): Pair<Int, ByteArray> {
        val s = addr.trim().lowercase()
        val pos = s.lastIndexOf('1')
        require(pos > 0) { "bad address" }
        val hrp = s.substring(0, pos)
        require(hrp == "alpha") { "bad hrp" }
        val data = s.substring(pos + 1).map {
            val v = B32REV.getOrElse(it.code) { -1 }
            require(v >= 0) { "bad bech32 char" }
            v
        }.toIntArray()
        val chk = polymod(hrpExpand(hrp) + data)
        val ver = when (chk) {
            1 -> 0
            0x2bc830a3 -> data[0]
            else -> throw IllegalArgumentException("bad address checksum")
        }
        require(ver == 0 || ver == 1 || ver == 2) { "unsupported witness version" }
        val progBytes = data.copyOfRange(1, data.size - 6).map { it.toByte() }.toByteArray()
        val prog = convertBits(progBytes, 5, 8, false).map { it.toByte() }.toByteArray()
        require(prog.isNotEmpty() && prog.size <= 40) { "bad witness program" }
        if (ver == 0) require(prog.size == 20) { "bad witness program" }
        if (ver != 0) require(prog.size == 32) { "bad witness program" }
        return ver to prog
    }

    /** alpha1… address → scriptPubKey bytes. */
    fun addrToSpk(addr: String): ByteArray {
        val (ver, prog) = decode(addr)
        return if (ver == 0) byteArrayOf(0x00, 0x14) + prog
        else byteArrayOf((0x50 + ver).toByte(), 0x20) + prog
    }
}
