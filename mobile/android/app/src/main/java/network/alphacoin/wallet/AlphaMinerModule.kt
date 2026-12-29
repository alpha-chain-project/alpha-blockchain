package network.alphacoin.wallet

import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.max
import kotlin.math.min

class AlphaMinerModule(reactContext: ReactApplicationContext) : ReactContextBaseJavaModule(reactContext) {
  private val pool = Executors.newCachedThreadPool()
  private val grindLock = Any()

  override fun getName(): String = "AlphaMiner"

  @ReactMethod
  fun cores(promise: Promise) {
    promise.resolve(Runtime.getRuntime().availableProcessors())
  }

  @ReactMethod
  fun grind(
    prefixHex: String,
    targetHex: String,
    poolHex: String,
    threadsIn: Double,
    durationMsIn: Double,
    nonceIn: Double,
    promise: Promise,
  ) {
    pool.execute {
      try {
        synchronized(grindLock) {
          promise.resolve(grindNow(prefixHex, targetHex, poolHex, threadsIn, durationMsIn, nonceIn))
        }
      } catch (e: Exception) {
        promise.reject("grind", e.message, e)
      }
    }
  }

  private fun grindNow(
    prefixHex: String,
    targetHex: String,
    poolHex: String,
    threadsIn: Double,
    durationMsIn: Double,
    nonceIn: Double,
  ): com.facebook.react.bridge.WritableMap {
    val prefix = hexToBytes(prefixHex)
    if (prefix.size < 76) throw IllegalArgumentException("work header is short")
    val target = hexToBytes(targetHex.padStart(64, '0'))
    val poolTarget = if (poolHex.isBlank()) null else hexToBytes(poolHex.padStart(64, '0'))
    val cores = Runtime.getRuntime().availableProcessors().coerceAtLeast(1)
    val threads = min(8, max(1, threadsIn.toInt())).coerceAtMost(cores)
    val durationMs = durationMsIn.toLong().coerceIn(80L, 1200L)
    val startNonce = nonceIn.toLong() and 0xffffffffL
    val version = (prefix[0].toInt() and 0xff) or
      ((prefix[1].toInt() and 0xff) shl 8) or
      ((prefix[2].toInt() and 0xff) shl 16) or
      ((prefix[3].toInt() and 0xff) shl 24)
    val v2 = version.toLong() and 0xffffffffL >= 0x40000000L

    val hashes = AtomicLong(0)
    val next = AtomicLong(startNonce)
    val blockNonce = AtomicInteger(-1)
    val shares = java.util.Collections.synchronizedList(mutableListOf<Int>())
    val stopAt = System.currentTimeMillis() + durationMs
    val workers = Array(threads) {
      Thread {
        val sha = MessageDigest.getInstance("SHA-256")
        val hdr = ByteArray(80)
        System.arraycopy(prefix, 0, hdr, 0, 76)
        val digest = ByteArray(32)
        while (blockNonce.get() < 0 && System.currentTimeMillis() < stopAt && shares.size < 40) {
          val n = next.getAndIncrement() and 0xffffffffL
          hdr[76] = (n and 0xff).toByte()
          hdr[77] = ((n shr 8) and 0xff).toByte()
          hdr[78] = ((n shr 16) and 0xff).toByte()
          hdr[79] = ((n shr 24) and 0xff).toByte()
          powDigest(sha, hdr, v2, digest)
          hashes.incrementAndGet()
          if (meetsTarget(digest, target)) {
            blockNonce.compareAndSet(-1, n.toInt())
            break
          }
          if (poolTarget != null && meetsTarget(digest, poolTarget)) {
            shares.add(n.toInt())
          }
        }
      }.also { it.start() }
    }
    workers.forEach { it.join() }

    val out = Arguments.createMap()
    out.putDouble("hashes", hashes.get().toDouble())
    val shareArr = Arguments.createArray()
    synchronized(shares) {
      for (n in shares) shareArr.pushInt(n)
    }
    out.putArray("shares", shareArr)
    out.putInt("block", blockNonce.get())
    out.putDouble("nextNonce", (next.get() and 0xffffffffL).toDouble())
    return out
  }

  companion object {
    private fun powDigest(sha: MessageDigest, header: ByteArray, v2: Boolean, out: ByteArray) {
      sha.reset()
      val first = sha.digest(header)
      sha.reset()
      val mid = sha.digest(first)
      if (v2) {
        val hashed = sha3_256(mid)
        System.arraycopy(hashed, 0, out, 0, 32)
      } else {
        System.arraycopy(mid, 0, out, 0, 32)
      }
    }

    // digest is the raw PoW hash. Consensus compares the reversed bytes to the target.
    private fun meetsTarget(digest: ByteArray, target: ByteArray): Boolean {
      for (i in 0 until 32) {
        val a = digest[31 - i].toInt() and 0xff
        val b = target[i].toInt() and 0xff
        if (a < b) return true
        if (a > b) return false
      }
      return true
    }

    private fun hexToBytes(hex: String): ByteArray {
      val clean = hex.trim().lowercase()
      if (clean.length % 2 != 0) throw IllegalArgumentException("bad hex")
      val out = ByteArray(clean.length / 2)
      for (i in out.indices) {
        out[i] = clean.substring(i * 2, i * 2 + 2).toInt(16).toByte()
      }
      return out
    }

    private fun u64(hex: String) = java.lang.Long.parseUnsignedLong(hex, 16)
    private val KRC = longArrayOf(
      u64("0000000000000001"), u64("0000000000008082"), u64("800000000000808a"),
      u64("8000000080008000"), u64("000000000000808b"), u64("0000000080000001"),
      u64("8000000080008081"), u64("8000000000008009"), u64("000000000000008a"),
      u64("0000000000000088"), u64("0000000080008009"), u64("000000008000000a"),
      u64("000000008000808b"), u64("800000000000008b"), u64("8000000000008089"),
      u64("8000000000008003"), u64("8000000000008002"), u64("8000000000000080"),
      u64("000000000000800a"), u64("800000008000000a"), u64("8000000080008081"),
      u64("8000000000008080"), u64("0000000080000001"), u64("8000000080008008"),
    )
    private val KROT = intArrayOf(1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14, 27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44)

    private fun rotl64(x: Long, n: Int): Long = (x shl n) or (x ushr (64 - n))

    private fun keccakF(s: LongArray) {
      for (round in 0 until 24) {
        val c0 = s[0] xor s[5] xor s[10] xor s[15] xor s[20]
        val c1 = s[1] xor s[6] xor s[11] xor s[16] xor s[21]
        val c2 = s[2] xor s[7] xor s[12] xor s[17] xor s[22]
        val c3 = s[3] xor s[8] xor s[13] xor s[18] xor s[23]
        val c4 = s[4] xor s[9] xor s[14] xor s[19] xor s[24]
        val d0 = c4 xor rotl64(c1, 1)
        val d1 = c0 xor rotl64(c2, 1)
        val d2 = c1 xor rotl64(c3, 1)
        val d3 = c2 xor rotl64(c4, 1)
        val d4 = c3 xor rotl64(c0, 1)
        for (i in 0 until 25 step 5) {
          s[i] = s[i] xor d0
          s[i + 1] = s[i + 1] xor d1
          s[i + 2] = s[i + 2] xor d2
          s[i + 3] = s[i + 3] xor d3
          s[i + 4] = s[i + 4] xor d4
        }
        var x = 1
        var y = 0
        var current = s[1]
        for (t in 0 until 24) {
          val nx = y
          val ny = (2 * x + 3 * y) % 5
          val idx = nx + 5 * ny
          val tmp = s[idx]
          s[idx] = rotl64(current, KROT[t])
          current = tmp
          x = nx
          y = ny
        }
        for (yy in 0 until 5) {
          val b = yy * 5
          val r0 = s[b]
          val r1 = s[b + 1]
          val r2 = s[b + 2]
          val r3 = s[b + 3]
          val r4 = s[b + 4]
          s[b] = r0 xor (r1.inv() and r2)
          s[b + 1] = r1 xor (r2.inv() and r3)
          s[b + 2] = r2 xor (r3.inv() and r4)
          s[b + 3] = r3 xor (r4.inv() and r0)
          s[b + 4] = r4 xor (r0.inv() and r1)
        }
        s[0] = s[0] xor KRC[round]
      }
    }

    private fun sha3_256(input: ByteArray): ByteArray {
      val rate = 136
      val s = LongArray(25)
      var off = 0
      while (off + rate <= input.size) {
        xorRate(s, input, off, rate)
        keccakF(s)
        off += rate
      }
      val block = ByteArray(rate)
      val remain = input.size - off
      if (remain > 0) System.arraycopy(input, off, block, 0, remain)
      block[remain] = (block[remain].toInt() xor 0x06).toByte()
      block[rate - 1] = (block[rate - 1].toInt() xor 0x80).toByte()
      xorRate(s, block, 0, rate)
      keccakF(s)
      val out = ByteArray(32)
      for (i in 0 until 4) {
        var v = s[i]
        for (b in 0 until 8) {
          out[i * 8 + b] = (v and 0xff).toByte()
          v = v ushr 8
        }
      }
      return out
    }

    private fun xorRate(s: LongArray, bytes: ByteArray, off: Int, len: Int) {
      var i = 0
      while (i < len) {
        var v = 0L
        for (b in 0 until 8) {
          v = v or ((bytes[off + i + b].toLong() and 0xffL) shl (8 * b))
        }
        s[i / 8] = s[i / 8] xor v
        i += 8
      }
    }
  }
}
