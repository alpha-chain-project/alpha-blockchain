package network.alphacoin.app.net

import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

/** Multi-endpoint Alpha API client with priority failover.
 *  Order: our VPS (alphacoin.network) → seed2 → direct IP → any healthy node.
 *  A dead/slow endpoint is skipped for a cooldown; the first healthy one wins. */
class AlphaApi(
    private val endpoints: List<String> = DEFAULT_ENDPOINTS,
) {
    companion object {
        val DEFAULT_ENDPOINTS = listOf(
            "https://alphacoin.network/api",   // priority 1 — our VPS node
            "https://seed2.alphacoin.network/api", // priority 2 — second seed
            "http://68.178.163.58/api",          // priority 3 — direct VPS IP
        )
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    private val failures = LongArray(endpoints.size)
    private val lastUsed = LongArray(endpoints.size) { -1 }

    @Volatile var activeEndpoint: String = endpoints.first()
        private set

    private fun ordered(): List<Int> {
        val now = System.currentTimeMillis()
        return endpoints.indices.sortedBy { i ->
            val failing = now - failures[i] < 30_000
            val score = if (failing) 1 else 0
            // healthy endpoints first, in configured priority order
            score * 1_000_000 + i
        }
    }

    suspend fun get(path: String): JSONObject = request(path, null)

    suspend fun post(path: String, body: String): JSONObject = request(path, body)

    /** JSON-body POST (posclaimd expects {"payload": "<hex>"}). */
    suspend fun postJson(path: String, json: String): JSONObject =
        withContext(Dispatchers.IO) {
            var lastErr: Exception? = null
            for (i in ordered()) {
                val base = endpoints[i]
                try {
                    val req = Request.Builder()
                        .url(base + "/" + path.trimStart('/'))
                        .post(okhttp3.RequestBody.create(
                            "application/json".toMediaType(), json))
                        .build()
                    client.newCall(req).execute().use { resp ->
                        val text = resp.body?.string() ?: throw IOException("empty body")
                        val j = JSONObject(text)
                        failures[i] = 0
                        activeEndpoint = base
                        lastUsed[i] = System.currentTimeMillis()
                        return@withContext j
                    }
                } catch (e: Exception) {
                    lastErr = e
                    failures[i] = System.currentTimeMillis()
                }
            }
            throw IOException("all endpoints unreachable", lastErr)
        }

    private suspend fun request(path: String, body: String?): JSONObject =
        withContext(Dispatchers.IO) {
            var lastErr: Exception? = null
            for (i in ordered()) {
                val base = endpoints[i]
                try {
                    val req = Request.Builder().url(base + "/" + path.trimStart('/')).apply {
                        if (body != null) {
                            post(FormBody.Builder().add("hex", body.removePrefix("hex=")).build())
                        }
                    }.build()
                    client.newCall(req).execute().use { resp ->
                        val text = resp.body?.string() ?: throw IOException("empty body")
                        val j = JSONObject(text)
                        if (!resp.isSuccessful && !j.has("error")) {
                            throw IOException("http ${resp.code}")
                        }
                        failures[i] = 0
                        activeEndpoint = base
                        lastUsed[i] = System.currentTimeMillis()
                        return@withContext j
                    }
                } catch (e: Exception) {
                    lastErr = e
                    failures[i] = System.currentTimeMillis()
                }
            }
            throw IOException("all endpoints unreachable", lastErr)
        }

    // ---- typed helpers (same surface as website /api) ----
    suspend fun stats() = get("stats")
    suspend fun blocks(n: Int = 20) = get("blocks?n=$n")
    suspend fun block(id: String) = get("block/" + enc(id))
    suspend fun tx(txid: String) = get("tx/" + enc(txid))
    suspend fun address(addr: String) = get("address/" + enc(addr))
    suspend fun balances(addrs: List<String>) = get("balances?addrs=" + addrs.joinToString(",") { enc(it) })
    suspend fun utxos(addr: String) = get("utxos/" + enc(addr))
    suspend fun locked(addrs: List<String>) = get("locked?addrs=" + addrs.joinToString(",") { enc(it) })
    suspend fun mempool() = get("mempool")
    suspend fun search(q: String) = get("search?q=" + enc(q))
    suspend fun stakes() = get("stakes")
    suspend fun stakeinfo() = get("stakeinfo")
    suspend fun pos() = get("pos")
    suspend fun markets() = get("markets")
    suspend fun posbonds(addr: String) = get("posbonds?address=" + enc(addr))
    suspend fun poswithdraw(addr: String) = get("poswithdraw?address=" + enc(addr))
    suspend fun posclaimd(payloadHex: String) =
        postJson("posclaimd", JSONObject().put("payload", payloadHex).toString())

    // ---- light-client pool ----
    suspend fun lightRegister(deviceId: String, address: String) =
        postJson("lightregister",
            JSONObject().put("device_id", deviceId).put("address", address).toString())
    suspend fun lightBeat(deviceId: String) =
        postJson("lightbeat", JSONObject().put("device_id", deviceId).toString())
    suspend fun lightAnswer(deviceId: String, challengeId: String, hash: String) =
        postJson("lightanswer", JSONObject()
            .put("device_id", deviceId).put("challenge_id", challengeId)
            .put("hash", hash).toString())
    suspend fun lightStatus(deviceId: String) =
        get("lightstatus?device_id=" + enc(deviceId))
    suspend fun recentTxs() = get("recenttxs")
    suspend fun broadcast(hexTx: String) = post("broadcast", "hex=$hexTx")

    private fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8")
}
