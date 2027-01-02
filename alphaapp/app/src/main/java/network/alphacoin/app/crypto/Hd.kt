package network.alphacoin.app.crypto

import android.content.Context
import java.security.SecureRandom
import network.alphacoin.app.crypto.Hashes.pbkdf2Sha512
import network.alphacoin.app.crypto.Hashes.sha256
import network.alphacoin.app.crypto.Secp256k1.b2n
import network.alphacoin.app.crypto.Secp256k1.n2b
import network.alphacoin.app.crypto.Secp256k1.privToPub
import java.math.BigInteger

/** BIP39 + BIP32 — byte-compatible with mobile/src/hd.js and the website wallet.
 *  IMPORTANT: child index is serialized LITTLE-endian (website quirk, kept for
 *  address compatibility). */
object Hd {
    private val N = Secp256k1.N
    private fun modN(a: BigInteger) = a.mod(N)

    private var wordlist: Array<String>? = null
    private var wordIndex: Map<String, Int>? = null

    fun init(context: Context) {
        if (wordlist == null) {
            val text = context.assets.open("bip39-english.txt").bufferedReader().readText()
            wordlist = text.trim().split("\n").toTypedArray()
            wordIndex = wordlist!!.mapIndexed { i, w -> w to i }.toMap()
        }
    }

    private fun words(): Array<String> = wordlist ?: error("Hd.init(context) not called")
    private fun wordMap(): Map<String, Int> = wordIndex ?: error("Hd.init(context) not called")

    fun mnemonicToSeed(mnemonic: String, passphrase: String = ""): ByteArray {
        // BIP39: password = mnemonic NFKD, salt = "mnemonic"+passphrase NFKD
        val norm = { s: String -> java.text.Normalizer.normalize(s, java.text.Normalizer.Form.NFKD) }
        val passBytes = norm(mnemonic.trim().lowercase().replace(Regex("\\s+"), " "))
            .toByteArray(Charsets.UTF_8)
        val saltBytes = norm("mnemonic" + passphrase).toByteArray(Charsets.UTF_8)
        return Hashes.pbkdf2Sha512(passBytes, saltBytes, 2048)
    }

    private fun checksumOk(words: List<String>): Boolean {
        val idx = wordMap()
        val bits = BooleanArray(words.size * 11)
        for ((wi, w) in words.withIndex()) {
            val v = idx[w] ?: return false
            for (i in 10 downTo 0) bits[wi * 11 + (10 - i)] = (v shr i) and 1 == 1
        }
        val ent = ByteArray(16)
        for (i in 0 until 128) {
            if (bits[i]) ent[i shr 3] = (ent[i shr 3].toInt() or (1 shl (7 - (i and 7)))).toByte()
        }
        val expect = sha256(ent)[0].toInt() shr 4 and 0xf
        var got = 0
        for (i in 0 until 4) got = (got shl 1) or (if (bits[128 + i]) 1 else 0)
        return expect == got
    }

    fun newMnemonic(): String {
        val w = words()
        val ent = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val cs = sha256(ent)[0].toInt() shr 4 and 0xf
        val bits = BooleanArray(132)
        for (i in 0 until 128) bits[i] = (ent[i shr 3].toInt() shr (7 - (i and 7)) and 1) == 1
        for (i in 0 until 4) bits[128 + i] = (cs shr (3 - i) and 1) == 1
        val out = mutableListOf<String>()
        for (i in 0 until 12) {
            var v = 0
            for (j in 0 until 11) v = (v shl 1) or (if (bits[i * 11 + j]) 1 else 0)
            out.add(w[v])
        }
        return out.joinToString(" ")
    }

    fun normalizeMnemonic(phrase: String): String =
        phrase.lowercase().replace(Regex("[^a-z\\s]"), " ").trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    fun readMnemonic(phrase: String): String {
        val ws = normalizeMnemonic(phrase).split(" ").filter { it.isNotEmpty() }
        require(ws.size == 12) { "Enter the 12 words from the wallet" }
        val idx = wordMap()
        require(ws.all { idx.containsKey(it) }) { "Enter the 12 words from the wallet" }
        require(checksumOk(ws)) { "These 12 words are not a valid wallet phrase" }
        return ws.joinToString(" ")
    }

    // ---- BIP32 (LE index quirk) ----
    data class Node(val priv: BigInteger, val cc: ByteArray)

    private fun u32le(n: Int): ByteArray =
        byteArrayOf((n and 0xff).toByte(), ((n shr 8) and 0xff).toByte(), ((n shr 16) and 0xff).toByte(), ((n shr 24) and 0xff).toByte())

    private fun master(seed: ByteArray): Node {
        val i = Hashes.hmacSha512("Bitcoin seed".toByteArray(Charsets.UTF_8), seed)
        return Node(b2n(i.copyOfRange(0, 32)), i.copyOfRange(32, 64))
    }

    private fun child(k: Node, index: Int): Node {
        val hard = index >= 0x80000000.toInt()
        val data = if (hard) {
            byteArrayOf(0) + n2b(k.priv, 32) + u32le(index)
        } else {
            privToPub(k.priv, true) + u32le(index)
        }
        val i = Hashes.hmacSha512(k.cc, data)
        val il = b2n(i.copyOfRange(0, 32))
        return Node(modN(il.add(k.priv)), i.copyOfRange(32, 64))
    }

    /** BIP84-style legacy address node: m/84'/0'/0'/0/0 (LE index). */
    fun legacyNode(seed: ByteArray): Node {
        var k = master(seed)
        for (i in intArrayOf(0x80000054.toInt(), 0x80000000.toInt(), 0x80000000.toInt(), 0, 0)) k = child(k, i)
        return k
    }

    /** Taproot/hybrid node: m/86'/0'/0'/0/0 → index base 0x80000056. */
    fun hybridNode(seed: ByteArray): Node {
        var k = master(seed)
        for (i in intArrayOf(0x80000056.toInt(), 0x80000000.toInt(), 0x80000000.toInt(), 0, 0)) k = child(k, i)
        return k
    }

    data class WalletKeys(
        val mnemonic: String,
        val priv: BigInteger,
        val pub: ByteArray,
        val pkh: ByteArray,       // hash160(pub) — legacy/segwit program
        val addr: String,         // alpha1 segwit v0 address
        val taprootPriv: BigInteger,
        val taprootPub: ByteArray,
        val pqSeed: ByteArray,
        val pqPk: ByteArray,
        val hybrid: String,       // bech32m v2 address
    )

    fun walletFromSeed(mnemonic: String, seed: ByteArray, context: Context): WalletKeys {
        val k = legacyNode(seed)
        val pub = privToPub(k.priv, true)
        val pkh = Hashes.hash160(pub)
        val addr = Bech32.segwitV0("alpha", pkh)

        // hybrid part — needs ML-DSA; done in Hybrid object to avoid circular dep
        val h = Hybrid.derive(seed)
        return WalletKeys(
            mnemonic = mnemonic,
            priv = k.priv,
            pub = pub,
            pkh = pkh,
            addr = addr,
            taprootPriv = h.taprootPriv,
            taprootPub = h.taprootPub,
            pqSeed = h.pqSeed,
            pqPk = h.pqPk,
            hybrid = h.hybrid,
        )
    }

    fun walletFromMnemonic(phrase: String, passphrase: String = "", context: Context): WalletKeys {
        val mnemonic = readMnemonic(phrase)
        val seed = mnemonicToSeed(mnemonic, passphrase)
        return walletFromSeed(mnemonic, seed, context)
    }
}
