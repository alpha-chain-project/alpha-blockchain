package network.alphacoin.app.crypto

import network.alphacoin.app.crypto.Hashes.sha256d
import network.alphacoin.app.crypto.Hashes.hash160
import network.alphacoin.app.crypto.Secp256k1.b2n
import network.alphacoin.app.crypto.Secp256k1.n2b
import java.math.BigInteger

object Base58 {
    private const val ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

    fun encodeCheck(payload: ByteArray): String {
        val data = payload + sha256d(payload).copyOfRange(0, 4)
        var n = BigInteger(1, data)
        val sb = StringBuilder()
        while (n.signum() > 0) {
            val (q, r) = n.divideAndRemainder(BigInteger.valueOf(58))
            sb.insert(0, ALPHABET[r.intValueExact()])
            n = q
        }
        for (b in data) {
            if (b == 0.toByte()) sb.insert(0, '1') else break
        }
        return sb.toString()
    }

    fun decodeCheck(s: String): ByteArray {
        var n = BigInteger.ZERO
        for (ch in s) {
            val idx = ALPHABET.indexOf(ch)
            require(idx >= 0) { "bad base58 char" }
            n = n.multiply(BigInteger.valueOf(58)).add(BigInteger.valueOf(idx.toLong()))
        }
        var hex = n.toString(16)
        if (hex.length % 2 == 1) hex = "0$hex"
        val bytes = ByteArray(hex.length / 2) { i ->
            hex.substring(i * 2, i * 2 + 2).toInt(16).toByte()
        }.toMutableList()
        var leading = 0
        for (ch in s) {
            if (ch == '1') leading++ else break
        }
        repeat(leading) { bytes.add(0, 0) }
        val u = bytes.toByteArray()
        require(u.size >= 4) { "bad base58 payload" }
        val chk = sha256d(u.copyOfRange(0, u.size - 4))
        for (k in 0 until 4) {
            require(chk[k] == u[u.size - 4 + k]) { "bad checksum" }
        }
        return u.copyOfRange(0, u.size - 4)
    }

    fun p2pkhAddress(pubkeyCompressed: ByteArray, version: Int = 0x00): String =
        encodeCheck(byteArrayOf(version.toByte()) + hash160(pubkeyCompressed))

    fun wifEncode(priv: BigInteger): String =
        encodeCheck(byteArrayOf(0x80.toByte()) + n2b(priv, 32) + byteArrayOf(1))

    fun wifDecode(w: String): BigInteger {
        val d = decodeCheck(w)
        require(d[0] == 0x80.toByte()) { "not a mainnet WIF" }
        return b2n(d.copyOfRange(1, 33))
    }

    fun addrToPkh(addr: String): ByteArray {
        val d = decodeCheck(addr)
        require(d.size == 21 && d[0] == 0.toByte()) { "legacy (1…) addresses only" }
        return d.copyOfRange(1, 21)
    }
}
