package network.alphacoin.app.crypto

import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.bouncycastle.jcajce.provider.digest.Keccak
import org.bouncycastle.jcajce.provider.digest.RIPEMD160

object Hashes {
    fun sha256(data: ByteArray): ByteArray =
        MessageDigest.getInstance("SHA-256").digest(data)

    fun sha256d(data: ByteArray): ByteArray = sha256(sha256(data))

    fun sha512(data: ByteArray): ByteArray =
        MessageDigest.getInstance("SHA-512").digest(data)

    fun ripemd160(data: ByteArray): ByteArray =
        RIPEMD160.Digest.getInstance("RIPEMD160").digest(data)

    fun hash160(data: ByteArray): ByteArray = ripemd160(sha256(data))

    fun hmacSha512(key: ByteArray, data: ByteArray): ByteArray {
        val mac = Mac.getInstance("HmacSHA512")
        mac.init(SecretKeySpec(key, "HmacSHA512"))
        return mac.doFinal(data)
    }

    /** FIPS 202 SHA3-256 (Keccak padding 0x06) — used for PoW-v2 digests. */
    fun sha3_256(data: ByteArray): ByteArray {
        val d = Keccak.Digest256()
        d.update(data)
        return d.digest()
    }

    /** PBKDF2-HMAC-SHA512, single 64-byte block (BIP39 seed). */
    fun pbkdf2Sha512(password: ByteArray, salt: ByteArray, iterations: Int): ByteArray {
        var u = hmacSha512(password, salt + byteArrayOf(0, 0, 0, 1))
        val t = u.copyOf()
        repeat(iterations - 1) {
            u = hmacSha512(password, u)
            for (j in 0 until 64) t[j] = (t[j].toInt() xor u[j].toInt()).toByte()
        }
        return t
    }
}
