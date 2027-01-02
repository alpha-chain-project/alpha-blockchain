package network.alphacoin.app.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Wallet secret storage — mnemonic sealed with an Android-Keystore AES/GCM
 *  key. The keystore key never leaves the TEE/StrongBox; ciphertext lives in
 *  SharedPreferences. allowBackup=false in the manifest keeps it off backups. */
class WalletStore(context: Context) {
    private val prefs = context.getSharedPreferences("alpha_wallet", Context.MODE_PRIVATE)

    private fun keystoreKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(KEY_ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        kg.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return kg.generateKey()
    }

    private fun encrypt(plain: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, keystoreKey())
        val ct = c.doFinal(plain.toByteArray(Charsets.UTF_8))
        val blob = c.iv + ct
        return Base64.encodeToString(blob, Base64.NO_WRAP)
    }

    private fun decrypt(b64: String): String {
        val blob = Base64.decode(b64, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, keystoreKey(), GCMParameterSpec(128, blob.copyOfRange(0, 12)))
        return String(c.doFinal(blob.copyOfRange(12, blob.size)), Charsets.UTF_8)
    }

    fun hasWallet(): Boolean = prefs.contains("mnemonic_enc")

    fun saveMnemonic(mnemonic: String) {
        prefs.edit().putString("mnemonic_enc", encrypt(mnemonic)).apply()
    }

    fun loadMnemonic(): String? =
        prefs.getString("mnemonic_enc", null)?.let { decrypt(it) }

    fun clear() {
        prefs.edit().clear().apply()
    }

    // non-secret cached addresses (safe to store plaintext)
    fun saveAddresses(legacy: String, hybrid: String) {
        prefs.edit()
            .putString("addr_legacy", legacy)
            .putString("addr_hybrid", hybrid)
            .apply()
    }

    fun legacyAddress(): String? = prefs.getString("addr_legacy", null)
    fun hybridAddress(): String? = prefs.getString("addr_hybrid", null)

    // ---- light-node device identity (non-secret) ----
    fun deviceId(): String {
        prefs.getString("light_device", null)?.let { return it }
        val id = java.util.UUID.randomUUID().toString().replace("-", "")
        prefs.edit().putString("light_device", id).apply()
        return id
    }

    fun lightEnabled(): Boolean = prefs.getBoolean("light_enabled", false)

    fun setLightEnabled(on: Boolean) {
        prefs.edit().putBoolean("light_enabled", on).apply()
    }

    companion object {
        private const val KEY_ALIAS = "alpha_wallet_key_v1"
    }
}
