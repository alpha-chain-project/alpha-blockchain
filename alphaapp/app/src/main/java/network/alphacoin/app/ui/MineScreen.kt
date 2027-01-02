package network.alphacoin.app.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import network.alphacoin.app.data.AppState
import org.json.JSONObject

/** Network status + light-client rewards — read-only chain stats.
 *  No mining features: Play policy keeps hashing out of this app. */
@Composable
fun MineScreen(state: AppState, padding: PaddingValues) {
    val scope = rememberCoroutineScope()
    var stats by remember { mutableStateOf<JSONObject?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }

    fun load() {
        scope.launch {
            loading = true; err = null
            try {
                stats = state.api.stats()
            } catch (e: Exception) { err = e.message }
            finally { loading = false }
        }
    }

    LaunchedEffect(Unit) { load() }

    Column(
        Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            Text("Network", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            TextButton(onClick = { load() }) { Text("Refresh", color = Accent2) }
        }
        if (loading) CircularProgressIndicator(color = Accent)
        err?.let { Text(it, color = Danger) }

        val s = stats
        if (s != null) {
            SectionCard(title = "Chain") {
                kv2("Block height", "${s.optInt("height", s.optInt("blocks", 0))}")
                kv2("Difficulty", s.opt("difficulty")?.toString() ?: "—")
                kv2("Hashrate", fmtHash(s.optDouble("hashrate", s.optDouble("networkHashrate", Double.NaN))))
                kv2("Peers", "${s.optInt("peers", s.optInt("connections", 0))}")
                kv2("Mempool txs", "${s.optInt("mempoolTxs", s.optInt("mempool_size", 0))}")
                kv2("Supply", "%.2f ALPHA".format(s.optDouble("supply", 0.0)))
            }
            SectionCard(title = "Issuance") {
                kv2("Subsidy", "10 ALPHA / block (era ${s.optInt("era", 0)})")
                kv2("Block time", "120 s target")
                kv2("Miner share", "94% subsidy · 80% fees")
                kv2("Validator pool", "5% subsidy · 20% fees")
                kv2("Light pool", "1% subsidy → app rewards")
            }
        }

        // ---- light-client rewards ----
        val light by state.lightStatus.collectAsState()
        val lightOn = state.lightNodeEnabled()
        SectionCard(title = "Light node rewards") {
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(
                        if (lightOn) "Light client active" else "Light client off",
                        color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                    )
                    DimText(
                        if (lightOn) "heartbeats + chain challenges every few minutes"
                        else "earn a share of the daily reward pool by staying online",
                        11,
                    )
                }
                Switch(
                    checked = lightOn,
                    onCheckedChange = { state.setLightNodeEnabled(it) },
                )
            }
            val ls = light
            if (lightOn && ls != null && ls.optBoolean("ok", false)) {
                Spacer(Modifier.height(8.dp))
                val online = if (ls.optBoolean("online", false)) "yes" else "no"
                val upPct = "%.1f%%".format(ls.optDouble("uptime_pct", 0.0))
                val passed = ls.optInt("challenges_passed", 0)
                val total = ls.optInt("challenges_total", 0)
                val elig = if (ls.optBoolean("eligible", false))
                    "yes - paid in daily pool split"
                else "not yet (needs 85%+ uptime and challenge pass)"
                kv2("Online", online)
                kv2("Uptime today", upPct)
                kv2("Challenges", "$passed/$total passed")
                kv2("Eligible", elig)
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}

private fun fmtHash(h: Double): String = when {
    h.isNaN() -> "—"
    h >= 1e12 -> "%.2f TH/s".format(h / 1e12)
    h >= 1e9 -> "%.2f GH/s".format(h / 1e9)
    h >= 1e6 -> "%.2f MH/s".format(h / 1e6)
    h >= 1e3 -> "%.2f KH/s".format(h / 1e3)
    else -> "%.0f H/s".format(h)
}

@Composable
fun kv2(k: String, v: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Text(k, color = InkDim, fontSize = 12.sp, modifier = Modifier.width(120.dp))
        Text(v, color = Color.White, fontSize = 12.sp)
    }
}
