package network.alphacoin.wallet

import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import java.util.concurrent.Executors
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

class AlphaPbkdfModule(reactContext: ReactApplicationContext) : ReactContextBaseJavaModule(reactContext) {
  private val pool = Executors.newSingleThreadExecutor()

  override fun getName(): String = "AlphaPbkdf"

  @ReactMethod
  fun pbkdf2Sha512(password: String, salt: String, iterations: Int, promise: Promise) {
    pool.execute {
      try {
        val spec = PBEKeySpec(password.toCharArray(), salt.toByteArray(Charsets.UTF_8), iterations, 512)
        val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA512")
        val bytes = factory.generateSecret(spec).encoded
        spec.clearPassword()
        promise.resolve(bytes.joinToString("") { b -> "%02x".format(b.toInt() and 0xff) })
      } catch (e: Exception) {
        promise.reject("pbkdf2", e.message, e)
      }
    }
  }
}
