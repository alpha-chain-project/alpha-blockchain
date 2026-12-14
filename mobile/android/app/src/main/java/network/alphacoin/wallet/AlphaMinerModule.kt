package network.alphacoin.wallet

import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

// Real CPU threads for PoW-v2: SHA-256d, then SHA3-256 when the header
// version is >= 0x40000000. Each thread owns its own MessageDigest.
class AlphaMinerModule(reactContext: ReactApplicationContext) : ReactContextBaseJavaModule(reactContext) {
  override fun getName(): String = "AlphaMiner"

  @ReactMethod
  fun cores(promise: Promise) {
    promise.resolve(Runtime.getRuntime().availableProcessors())
  }

  @ReactMethod
  fun grind(
    headerHex: String,
    targetHex: String,
    poolHex: String,
    threads: Int,
    millis: Int,
    startNonce: Double,
    promise: Promise
  ) {
    Thread {
      try {
        promise.resolve(runGrind(headerHex, targetHex, poolHex, threads, millis, startNonce))
      } catch (e: Exception) {
        promise.reject("miner", e.message, e)
      }
    }.start()
  }

  private fun runGrind(
    headerHex: String,
    targetHex: String,
    poolHex: String,
    threads: Int,
    millis: Int,
    startNonce: Double
  ): com.facebook.react.bridge.WritableMap {
    val head = hexToBytes(headerHex)
    if (head.size < 76) throw IllegalArgumentException("short header")
    val prefix = head.copyOf(76)
    val target = hexToBytes(targetHex)
    if (target.size != 32) throw IllegalArgumentException("bad target")
    val pool = if (poolHex.isBlank()) null else hexToBytes(poolHex)
    if (pool != null && pool.size != 32) throw IllegalArgumentException("bad pool target")
    MessageDigest.getInstance("SHA3-256")

    val nThreads = threads.coerceIn(1, 8)
    val budget = millis.coerceIn(50, 2000)
    val origin = (startNonce.toLong() and 0xffffffffL).toInt()
    val stop = AtomicBoolean(false)
    val hashes = AtomicLong(0)
    val blockNonce = AtomicInteger(-1)
    val shares = java.util.Collections.synchronizedList(ArrayList<Int>())
    val endAt = System.currentTimeMillis() + budget
    val poolExec = Executors.newFixedThreadPool(nThreads)

    for (tid in 0 until nThreads) {
      poolExec.execute {
        val sha = MessageDigest.getInstance("SHA-256")
        val sha3 = MessageDigest.getInstance("SHA3-256")
        val header = ByteArray(80)
        System.arraycopy(prefix, 0, header, 0, 76)
        var n = origin + tid
        var counted = 0L
        while (!stop.get() && System.currentTimeMillis() < endAt) {
          header[76] = (n and 0xff).toByte()
          header[77] = ((n ushr 8) and 0xff).toByte()
          header[78] = ((n ushr 16) and 0xff).toByte()
          header[79] = ((n ushr 24) and 0xff).toByte()
          val dig = pow(sha, sha3, header)
          counted++
          if (meets(dig, target)) {
            blockNonce.compareAndSet(-1, n)
            stop.set(true)
            break
          } else if (pool != null && meets(dig, pool)) {
            if (shares.size < 40) shares.add(n)
          }
          n += nThreads
        }
        hashes.addAndGet(counted)
      }
    }
    poolExec.shutdown()
    poolExec.awaitTermination((budget + 1500).toLong(), TimeUnit.MILLISECONDS)

    val map = Arguments.createMap()
    map.putDouble("hashes", hashes.get().toDouble())
    val arr = Arguments.createArray()
    for (s in shares) arr.pushInt(s)
    map.putArray("shares", arr)
    map.putInt("block", blockNonce.get())
    var next = origin
    // Each thread stepped by nThreads; the farthest walk is enough to resume.
    // Resume just after the span we covered, using the hash count.
    val stepped = hashes.get()
    next = (origin.toLong() + stepped).toInt()
    map.putDouble("nextNonce", (next.toLong() and 0xffffffffL).toDouble())
    return map
  }

  private fun pow(sha: MessageDigest, sha3: MessageDigest, header: ByteArray): ByteArray {
    sha.reset()
    val first = sha.digest(header)
    sha.reset()
    val second = sha.digest(first)
    val version = (header[0].toInt() and 0xff) or
      ((header[1].toInt() and 0xff) shl 8) or
      ((header[2].toInt() and 0xff) shl 16) or
      ((header[3].toInt() and 0xff) shl 24)
    if (version >= 0x40000000) {
      sha3.reset()
      return sha3.digest(second)
    }
    return second
  }

  // Digest compared as a little-endian integer against the big-endian target.
  private fun meets(hash: ByteArray, target: ByteArray): Boolean {
    for (i in 0 until 32) {
      val a = hash[31 - i].toInt() and 0xff
      val b = target[i].toInt() and 0xff
      if (a != b) return a < b
    }
    return true
  }

  private fun hexToBytes(hex: String): ByteArray {
    val h = hex.trim()
    val out = ByteArray(h.length / 2)
    var i = 0
    while (i < out.size) {
      out[i] = h.substring(i * 2, i * 2 + 2).toInt(16).toByte()
      i++
    }
    return out
  }
}
