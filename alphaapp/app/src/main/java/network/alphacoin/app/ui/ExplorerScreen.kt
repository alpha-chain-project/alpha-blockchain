package network.alphacoin.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavHostController
import kotlinx.coroutines.launch
import network.alphacoin.app.data.AppState
import org.json.JSONObject

@Composable
fun ExplorerScreen(state: AppState, padding: PaddingValues, nav: NavHostController) {
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var blocks by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var txs by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var err by remember { mutableStateOf<String?>(null) }
    val navBack = nav

    fun load() {
        scope.launch {
            loading = true; err = null
            try {
                val b = state.api.blocks(25)
                val arr = b.optJSONArray("blocks") ?: b.optJSONArray("data") ?: JSONArrayEmpty
                blocks = (0 until arr.length()).map { arr.getJSONObject(it) }
                val t = state.api.recentTxs()
                val ta = t.optJSONArray("transactions") ?: t.optJSONArray("txs") ?: JSONArrayEmpty
                txs = (0 until ta.length()).map { ta.getJSONObject(it) }
            } catch (e: Exception) {
                err = e.message ?: "explorer unreachable"
            } finally { loading = false }
        }
    }

    LaunchedEffect(Unit) { load() }

    LazyColumn(
        Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            Text("Explorer", color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        }
        item {
            OutlinedTextField(
                value = query, onValueChange = { query = it },
                label = { Text("Search block height, txid or address") },
                modifier = Modifier.fillMaxWidth(), singleLine = true,
                colors = fieldColors(),
                trailingIcon = {
                    TextButton(onClick = {
                        val q = query.trim()
                        if (q.isEmpty()) return@TextButton
                        scope.launch {
                            try {
                                val r = state.api.search(q)
                                when (r.optString("type")) {
                                    "block" -> navBack.navigate("block/" + r.optString("id"))
                                    "tx" -> navBack.navigate("tx/" + r.optString("id"))
                                    "address" -> navBack.navigate("address/" + r.optString("id"))
                                    else -> err = "no result for $q"
                                }
                            } catch (e: Exception) { err = e.message }
                        }
                    }) { Text("Go", color = Accent2) }
                },
            )
        }
        if (loading) item { Box(Modifier.fillMaxWidth().padding(20.dp), contentAlignment = androidx.compose.ui.Alignment.Center) { CircularProgressIndicator(color = Accent) } }
        err?.let { item { Text(it, color = Danger, fontSize = 12.sp) } }

        item { Text("Latest blocks", color = Accent2, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) }
        items(blocks) { b ->
            val h = b.optInt("height", b.optInt("number", 0))
            SectionCard(modifier = Modifier.clickable { navBack.navigate("block/$h") }) {
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Block #$h", color = Color.White, fontWeight = FontWeight.SemiBold)
                        Mono(b.optString("hash", "").take(18) + "…", InkDim, 11)
                    }
                    DimText("${b.optInt("nTx", b.optInt("txCount", 0))} tx", 12)
                }
            }
        }
        item { Text("Recent transactions", color = Accent2, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 8.dp)) }
        items(txs) { t ->
            val txid = t.optString("txid", "")
            SectionCard(modifier = Modifier.clickable { navBack.navigate("tx/$txid") }) {
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Mono(txid.take(20) + "…", Color.White, 12)
                        DimText("block ${t.optInt("height", 0)}", 11)
                    }
                    Text("%.4f".format(t.optDouble("value", 0.0)), color = Accent, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

private val JSONArrayEmpty = org.json.JSONArray()
