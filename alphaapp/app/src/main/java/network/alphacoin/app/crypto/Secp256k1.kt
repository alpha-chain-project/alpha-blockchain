package network.alphacoin.app.crypto

import java.math.BigInteger
import java.security.SecureRandom
import network.alphacoin.app.crypto.Hashes.sha256
import network.alphacoin.app.crypto.Hashes.sha256d

/** secp256k1 over BigInteger — port of mobile/src/alphacrypto.js. */
object Secp256k1 {
    val P = BigInteger("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F", 16)
    val N = BigInteger("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141", 16)
    val Gx = BigInteger("79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798", 16)
    val Gy = BigInteger("483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8", 16)

    private val rnd = SecureRandom()

    private fun mod(a: BigInteger) = a.mod(P)
    private fun modN(a: BigInteger) = a.mod(N)

    private fun invMod(x: BigInteger, m: BigInteger): BigInteger =
        x.mod(m).modInverse(m)

    private fun inv(x: BigInteger) = invMod(x, P)
    private fun invN(x: BigInteger) = invMod(x, N)

    data class Point(val x: BigInteger, val y: BigInteger)

    private fun padd(p: Point?, q: Point?): Point? {
        if (p == null) return q
        if (q == null) return p
        if (p.x == q.x) {
            return if (mod(p.y.add(q.y)) == BigInteger.ZERO) null else pdouble(p)
        }
        val m = mod(q.y.subtract(p.y).multiply(inv(q.x.subtract(p.x))))
        val x3 = mod(m.multiply(m).subtract(p.x).subtract(q.x))
        return Point(x3, mod(m.multiply(p.x.subtract(x3)).subtract(p.y)))
    }

    private fun pdouble(p: Point?): Point? {
        if (p == null) return null
        if (p.y == BigInteger.ZERO) return null
        val m = mod(BigInteger.valueOf(3).multiply(p.x).multiply(p.x).multiply(inv(p.y.multiply(BigInteger.valueOf(2)))))
        val x3 = mod(m.multiply(m).subtract(p.x.multiply(BigInteger.valueOf(2))))
        return Point(x3, mod(m.multiply(p.x.subtract(x3)).subtract(p.y)))
    }

    fun pmult(k: BigInteger, p: Point = Point(Gx, Gy)): Point? {
        var r: Point? = null
        var pt: Point? = p
        var kk = k
        while (kk.signum() > 0) {
            if (kk.testBit(0)) r = padd(r, pt)
            pt = pdouble(pt)
            kk = kk.shiftRight(1)
        }
        return r
    }

    fun n2b(n: BigInteger, len: Int): ByteArray {
        val out = ByteArray(len)
        var v = n
        for (i in len - 1 downTo 0) {
            out[i] = (v.and(BigInteger.valueOf(255))).toInt().toByte()
            v = v.shiftRight(8)
        }
        return out
    }

    fun b2n(b: ByteArray): BigInteger {
        var n = BigInteger.ZERO
        for (x in b) n = n.shiftLeft(8).add(BigInteger.valueOf((x.toInt() and 0xff).toLong()))
        return n
    }

    fun privToPub(priv: BigInteger, compressed: Boolean = true): ByteArray {
        val pt = pmult(priv)!!
        if (!compressed) {
            return byteArrayOf(4) + n2b(pt.x, 32) + n2b(pt.y, 32)
        }
        return byteArrayOf(if (pt.y.testBit(0)) 3 else 2) + n2b(pt.x, 32)
    }

    /** Low-S DER ECDSA signature over a 32-byte sighash. */
    fun ecdsaSign(z: ByteArray, priv: BigInteger): ByteArray {
        var r: BigInteger
        var s: BigInteger
        var k: BigInteger
        do {
            val rb = ByteArray(32).also { rnd.nextBytes(it) }
            k = b2n(rb).mod(N.subtract(BigInteger.ONE)).add(BigInteger.ONE)
            r = b2n(privToPub(k, false).copyOfRange(1, 33)).mod(N)
        } while (r == BigInteger.ZERO)
        s = invN(k).multiply(b2n(z).add(r.multiply(priv)).mod(N)).mod(N)
        if (s > N.shiftRight(1)) s = N.subtract(s)
        return derEncode(r, s)
    }

    private fun derInt(v: BigInteger): ByteArray {
        var b = n2b(v, 32)
        var i = 0
        while (i < 31 && b[i] == 0.toByte() && (b[i + 1].toInt() and 0x80) == 0) i++
        b = b.copyOfRange(i, 32)
        if ((b[0].toInt() and 0x80) != 0) b = byteArrayOf(0) + b
        return b
    }

    private fun derEncode(r: BigInteger, s: BigInteger): ByteArray {
        val dr = derInt(r)
        val ds = derInt(s)
        return byteArrayOf(
            0x30, (4 + dr.size + ds.size).toByte(),
            0x02, dr.size.toByte()
        ) + dr + byteArrayOf(0x02, ds.size.toByte()) + ds
    }

    /** Compact (r||s) 64-byte signature used by taproot sighash. */
    fun compactSign(msg32: ByteArray, priv: BigInteger): ByteArray {
        var k: BigInteger
        var r: BigInteger
        var s: BigInteger
        do {
            val rb = ByteArray(32).also { rnd.nextBytes(it) }
            k = b2n(rb).mod(N.subtract(BigInteger.ONE)).add(BigInteger.ONE)
            val pub = privToPub(k, false)
            r = b2n(pub.copyOfRange(1, 33)).mod(N)
        } while (r == BigInteger.ZERO)
        s = b2n(msg32).add(r.multiply(priv)).mod(N).multiply(powMod(k, N.subtract(BigInteger.valueOf(2)))).mod(N)
        if (s > N.shiftRight(1)) s = N.subtract(s)
        return n2b(r, 32) + n2b(s, 32)
    }

    fun powMod(base: BigInteger, exp: BigInteger): BigInteger {
        var r = BigInteger.ONE
        var b = base.mod(N)
        var e = exp
        while (e.signum() > 0) {
            if (e.testBit(0)) r = r.multiply(b).mod(N)
            b = b.multiply(b).mod(N)
            e = e.shiftRight(1)
        }
        return r
    }

    fun randomPriv(): BigInteger =
        b2n(ByteArray(32).also { rnd.nextBytes(it) }).mod(N.subtract(BigInteger.ONE)).add(BigInteger.ONE)
}
