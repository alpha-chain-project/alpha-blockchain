package network.alphacoin.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import network.alphacoin.app.data.AppState
import network.alphacoin.app.net.MarketApi
import org.json.JSONObject

private val COINS = listOf(
    Triple("bitcoin", "BTC", "Bitcoin"),
    Triple("ethereum", "ETH", "Ethereum"),
    Triple("binancecoin", "BNB", "BNB"),
)

@Composable
fun MarketScreen(state: AppState, padding: PaddingValues) {
    val scope = rememberCoroutineScope()
    var prices by remember { mutableStateOf<Map<String, MarketApi.CoinPrice>>(emptyMap()) }
    var alphaPrice by remember { mutableStateOf<Double?>(null) }
    var alphaCandles by remember { mutableStateOf<List<MarketApi.Candle>>(emptyList()) }
    var selected by remember { mutableStateOf<String?>(null) }
    var candles by remember { mutableStateOf<List<MarketApi.Candle>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var err by remember { mutableStateOf<String?>(null) }

    fun load() {
        scope.launch {
            loading = true; err = null
            try {
                val ids = COINS.map { it.first } + "solana"
                prices = state.market.prices(ids)
                // ALPHA price + candles from the chain's own DEX market
                try {
                    val mk = state.api.markets()
                    val arr = mk.optJSONArray("markets") ?: mk.optJSONArray("data")
                        ?: mk.optJSONArray("result")
                    var mid = ""
                    if (arr != null && arr.length() > 0) {
                        val m0 = arr.getJSONObject(0)
                        mid = m0.optString("market", m0.optString("id",
                            m0.optString("market_id", m0.optString("name", ""))))
                    } else if (mk.has("markets") && mk.opt("markets") is org.json.JSONArray) {
                        mid = ""
                    }
                    if (mid.isNotEmpty()) {
                        val tr = state.api.get("trades?market=" + mid + "&limit=1")
                        val ta = tr.optJSONArray("trades") ?: tr.optJSONArray("data")
                        if (ta != null && ta.length() > 0) {
                            val t0 = ta.getJSONObject(0)
                            alphaPrice = t0.optDouble("price", t0.optDouble("rate", Double.NaN))
                                .takeIf { !it.isNaN() }
                        }
                        try {
                            val cv = state.api.get("ohlcv?market=" + mid + "&interval=1h&limit=168")
                            val ca = cv.optJSONArray("candles") ?: cv.optJSONArray("data") ?: cv.optJSONArray("ohlcv")
                            if (ca != null && ca.length() > 1) {
                                val rows = (0 until ca.length()).mapNotNull { i ->
                                    when (val c = ca.opt(i)) {
                                        is org.json.JSONArray -> MarketApi.Candle(
                                            c.optLong(0), c.optDouble(1), c.optDouble(2),
                                            c.optDouble(3), c.optDouble(4))
                                        is JSONObject -> MarketApi.Candle(
                                            0, c.optDouble("open"), c.optDouble("high"),
                                            c.optDouble("low"), c.optDouble("close"))
                                        else -> null
                                    }
                                }
                                if (rows.isNotEmpty()) alphaCandles = rows
                            }
                        } catch (_: Exception) {}
                    }
                } catch (_: Exception) {}
            } catch (e: Exception) {
                err = e.message ?: "market data unavailable"
            } finally { loading = false }
        }
    }

    LaunchedEffect(Unit) { load() }

    LazyColumn(
        Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Market", color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                TextButton(onClick = { load() }) { Text("Refresh", color = Accent2) }
            }
        }
        // ALPHA card
        item {
            SectionCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("ALPHA", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                        Text("Alpha Blockchain", color = InkDim, fontSize = 12.sp)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text(
                            alphaPrice?.let { "\$%.4f".format(it) } ?: "—",
                            color = Accent, fontSize = 18.sp, fontWeight = FontWeight.Bold,
                        )
                        Text("on-chain DEX", color = InkFaint, fontSize = 11.sp)
                    }
                }
                if (alphaCandles.isNotEmpty()) PriceChart(alphaCandles)
            }
        }
        // majors
        items(COINS) { (id, sym, name) ->
            val p = prices[id]
            SectionCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(sym, color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                        Text(name, color = InkDim, fontSize = 12.sp)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text(
                            p?.let { if (it.priceUsd.isNaN()) "—" else "\$%,.2f".format(it.priceUsd) } ?: if (loading) "…" else "—",
                            color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                        )
                        val ch = p?.change24h
                        if (ch != null && !ch.isNaN()) {
                            Text(
                                "%.2f%% 24h".format(ch),
                                color = if (ch >= 0) Accent else Danger,
                                fontSize = 12.sp,
                            )
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                val isSel = selected == id
                TextButton(onClick = {
                    selected = if (isSel) null else id
                    if (!isSel) {
                        scope.launch {
                            try { candles = state.market.ohlc(id, 30) }
                            catch (e: Exception) { candles = emptyList() }
                        }
                    }
                }) { Text(if (isSel) "Hide chart" else "Show 30d chart", color = Accent2, fontSize = 12.sp) }
                if (isSel && candles.isNotEmpty()) {
                    PriceChart(candles)
                }
            }
        }
        err?.let { item { Text(it, color = Danger, fontSize = 12.sp) } }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
fun PriceChart(candles: List<MarketApi.Candle>) {
    val closes = candles.map { it.close }
    if (closes.isEmpty()) return
    val min = closes.min()
    val max = closes.max()
    val range = if (max - min == 0.0) 1.0 else max - min
    Canvas(
        Modifier.fillMaxWidth().height(140.dp).padding(vertical = 8.dp),
    ) {
        val w = size.width
        val h = size.height
        val path = Path()
        closes.forEachIndexed { i, c ->
            val x = w * i / (closes.size - 1).coerceAtLeast(1)
            val y = h - ((c - min) / range * h).toFloat()
            if (i == 0) path.moveTo(x.toFloat(), y.toFloat()) else path.lineTo(x.toFloat(), y.toFloat())
        }
        drawPath(path, Accent, style = Stroke(width = 3f))
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text("low \$%.2f".format(min), color = InkFaint, fontSize = 10.sp)
        Text("high \$%.2f".format(max), color = InkFaint, fontSize = 10.sp)
    }
}
