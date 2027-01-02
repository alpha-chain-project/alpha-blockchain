package network.alphacoin.app.net

import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject

/** Free market data — CoinGecko public API (no key, rate-limited).
 *  Falls back to CoinPaprika if CoinGecko is unreachable. */
class MarketApi {
    companion object {
        private const val CG = "https://api.coingecko.com/api/v3"
        private const val CP = "https://api.coinpaprika.com/v1"
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    private fun getJson(url: String): JSONObject {
        val req = Request.Builder().url(url)
            .header("User-Agent", "AlphaApp/1.0")
            .header("Accept", "application/json")
            .build()
        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string() ?: throw IOException("empty body")
            if (!resp.isSuccessful) throw IOException("http ${resp.code}")
            return JSONObject(text)
        }
    }

    private fun getText(url: String): String {
        val req = Request.Builder().url(url)
            .header("User-Agent", "AlphaApp/1.0")
            .build()
        client.newCall(req).execute().use { resp ->
            val text = resp.body?.string() ?: throw IOException("empty body")
            if (!resp.isSuccessful) throw IOException("http ${resp.code}")
            return text
        }
    }

    data class CoinPrice(val id: String, val symbol: String, val name: String,
                         val priceUsd: Double, val change24h: Double,
                         val marketCap: Double, val volume24h: Double)

    /** Prices for ALPHA + majors. ALPHA has no CoinGecko listing — caller
     *  merges it from the chain's own market data. */
    suspend fun prices(ids: List<String>): Map<String, CoinPrice> = withContext(Dispatchers.IO) {
        val out = mutableMapOf<String, CoinPrice>()
        try {
            val j = getJson("$CG/simple/price?ids=${ids.joinToString(",")}" +
                "&vs_currencies=usd&include_24hr_change=true&include_market_cap=true&include_24hr_vol=true")
            for (id in ids) {
                val o = j.optJSONObject(id) ?: continue
                out[id] = CoinPrice(
                    id = id,
                    symbol = id.uppercase(),
                    name = id.replaceFirstChar { it.uppercase() },
                    priceUsd = o.optDouble("usd", Double.NaN),
                    change24h = o.optDouble("usd_24h_change", Double.NaN),
                    marketCap = o.optDouble("usd_market_cap", Double.NaN),
                    volume24h = o.optDouble("usd_24h_vol", Double.NaN),
                )
            }
        } catch (e: Exception) {
            // CoinPaprika fallback: tickers endpoint
            try {
                val t = getText("$CP/tickers?quotes=USD")
                val arr = JSONArray(t)
                val want = ids.map { it.lowercase() }.toSet()
                for (i in 0 until arr.length()) {
                    val o = arr.getJSONObject(i)
                    val sym = o.optString("symbol", "").lowercase()
                    if (sym in want && out[sym] == null) {
                        val q = o.optJSONArray("quotes")?.optJSONObject(0) ?: continue
                        out[sym] = CoinPrice(
                            id = sym, symbol = sym.uppercase(),
                            name = o.optString("name", sym),
                            priceUsd = q.optDouble("price", Double.NaN),
                            change24h = q.optDouble("percent_change_24h", Double.NaN),
                            marketCap = q.optDouble("market_cap", Double.NaN),
                            volume24h = q.optDouble("volume_24h", Double.NaN),
                        )
                    }
                }
            } catch (e2: Exception) {
                throw IOException("market api unreachable", e)
            }
        }
        out
    }

    data class Candle(val t: Long, val open: Double, val high: Double,
                      val low: Double, val close: Double)

    /** OHLC candles for a CoinGecko coin id. intervals: 1h,24h,7d,30d,1y */
    suspend fun ohlc(coinId: String, days: Int): List<Candle> = withContext(Dispatchers.IO) {
        try {
            val text = getText("$CG/coins/$coinId/ohlc?vs_currency=usd&days=$days")
            val arr = JSONArray(text)
            val out = mutableListOf<Candle>()
            for (i in 0 until arr.length()) {
                val c = arr.getJSONArray(i)
                out.add(Candle(c.getLong(0), c.getDouble(1), c.getDouble(2),
                    c.getDouble(3), c.getDouble(4)))
            }
            out
        } catch (e: Exception) {
            throw IOException("ohlc failed", e)
        }
    }
}
