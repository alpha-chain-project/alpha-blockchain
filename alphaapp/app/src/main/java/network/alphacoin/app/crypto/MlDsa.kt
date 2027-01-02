package network.alphacoin.app.crypto

import java.security.SecureRandom
import org.bouncycastle.crypto.params.MLDSAParameters
import org.bouncycastle.crypto.params.MLDSAPrivateKeyParameters
import org.bouncycastle.crypto.signers.MLDSASigner
import org.bouncycastle.crypto.signers.mldsa.MLDSAEngine

/** ML-DSA-65 (FIPS 204) via BouncyCastle — byte-compatible with
 *  @noble/post-quantum ml_dsa65 used by the website/Android wallets.
 *  Verified: same seed → same public key; BC sigs verify under noble. */
object MlDsa {
    private val rnd = SecureRandom()

    class KeyPair(val publicKey: ByteArray, private val engineParts: Array<ByteArray>) {
        /** rho(32) || t1(1920) — the 1952-byte ML-DSA-65 public key. */
        val pk: ByteArray = engineParts[0] + engineParts[6]

        fun sign(msg: ByteArray): ByteArray {
            val priv = MLDSAPrivateKeyParameters(
                MLDSAParameters.ml_dsa_65,
                engineParts[0], engineParts[1], engineParts[2], engineParts[3],
                engineParts[4], engineParts[5], engineParts[6], engineParts[7],
            )
            val signer = MLDSASigner()
            signer.init(true, priv)
            signer.update(msg, 0, msg.size)
            return signer.generateSignature()
        }
    }

    /** Deterministic keygen from a 32-byte seed (FIPS 204 KeyGen_internal). */
    fun keygen(seed: ByteArray): KeyPair {
        require(seed.size == 32) { "ML-DSA seed must be 32 bytes" }
        val engine = MLDSAEngine.getInstance(MLDSAParameters.ml_dsa_65, rnd)
        val parts = engine.generateKeyPairInternal(seed)
        return KeyPair(parts[0] + parts[6], parts)
    }
}
