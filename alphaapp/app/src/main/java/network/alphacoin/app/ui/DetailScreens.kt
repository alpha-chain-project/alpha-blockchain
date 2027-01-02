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

@Composable
fun TxDetailScreen(state: AppState, txid: String) {
    val scope = rememberCoroutineScope()
    var tx by remember { mutableStateOf<JSONObject?>(null) }
    var err by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(txid) {
        scope.launch {
            try { tx = state.api.tx(txid) } catch (e: Exception) { err = e.message }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Transaction", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        err?.let { Text(it, color = Danger) }
        val t = tx
        if (t == null && err == null) {
            CircularProgressIndicator(color = Accent)
        } else if (t != null) {
            SectionCard {
                Mono(t.optString("txid", txid), Color.White, 12)
                Spacer(Modifier.height(8.dp))
                kv("Confirmations", "${t.optInt("confirmations", t.optInt("height", 0))}")
                kv("Block", "${t.optInt("blockheight", t.optInt("height", 0))}")
                kv("Fee", "%.8f ALPHA".format(t.optDouble("fee", 0.0)))
                kv("Size", "${t.optInt("size", 0)} bytes")
            }
            val vins = t.optJSONArray("vin")
            if (vins != null && vins.length() > 0) {
                SectionCard(title = "Inputs (${vins.length()})") {
                    for (i in 0 until minOf(vins.length(), 20)) {
                        val v = vins.getJSONObject(i)
                        Mono("${v.optString("txid", "").take(16)}…:${v.optInt("vout", 0)}", InkDim, 11)
                    }
                }
            }
            val vouts = t.optJSONArray("vout")
            if (vouts != null && vouts.length() > 0) {
                SectionCard(title = "Outputs (${vouts.length()})") {
                    for (i in 0 until vouts.length()) {
                        val o = vouts.getJSONObject(i)
                        Row(Modifier.fillMaxWidth()) {
                            Column(Modifier.weight(1f)) {
                                Mono(o.optJSONObject("scriptPubKey")?.optString("hex", "")?.take(24) ?: "", InkDim, 10)
                            }
                            Text("%.8f".format(o.optDouble("value", 0.0) / 1e8), color = Accent, fontSize = 13.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun BlockDetailScreen(state: AppState, id: String) {
    val scope = rememberCoroutineScope()
    var block by remember { mutableStateOf<JSONObject?>(null) }
    var err by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(id) {
        scope.launch {
            try { block = state.api.block(id) } catch (e: Exception) { err = e.message }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Block", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        err?.let { Text(it, color = Danger) }
        val b = block
        if (b == null && err == null) {
            CircularProgressIndicator(color = Accent)
        } else if (b != null) {
            SectionCard {
                kv("Height", "${b.optInt("height", 0)}")
                kv("Hash", b.optString("hash", ""))
                kv("Time", "${b.optLong("time", 0)}")
                kv("Tx count", "${b.optInt("nTx", b.optJSONArray("tx")?.length() ?: 0)}")
                kv("Merkle root", b.optString("merkleroot", ""))
                kv("Nonce", "${b.optLong("nonce", 0)}")
                kv("Bits", "${b.optString("bits", "")}")
            }
            val txs = b.optJSONArray("tx")
            if (txs != null) {
                SectionCard(title = "Transactions") {
                    for (i in 0 until minOf(txs.length(), 50)) {
                        val t = txs.getJSONObject(i)
                        Mono((t.optString("txid", "")).take(24) + "…", InkDim, 11)
                    }
                }
            }
        }
    }
}

@Composable
fun AddressScreen(state: AppState, addr: String) {
    val scope = rememberCoroutineScope()
    var info by remember { mutableStateOf<JSONObject?>(null) }
    var err by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(addr) {
        scope.launch {
            try { info = state.api.address(addr) } catch (e: Exception) { err = e.message }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Address", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Mono(addr, Accent2, 12)
        err?.let { Text(it, color = Danger) }
        val a = info
        if (a == null && err == null) {
            CircularProgressIndicator(color = Accent)
        } else if (a != null) {
            SectionCard {
                kv("Balance", "%.8f ALPHA".format(a.optDouble("balance", 0.0)))
                kv("Received", "%.8f".format(a.optDouble("totalReceived", a.optDouble("received", 0.0))))
                kv("Sent", "%.8f".format(a.optDouble("totalSent", a.optDouble("sent", 0.0))))
                kv("Tx count", "${a.optInt("txCount", a.optInt("nTx", 0))}")
            }
            val utxos = a.optJSONArray("utxos")
            if (utxos != null && utxos.length() > 0) {
                SectionCard(title = "UTXOs (${utxos.length()})") {
                    for (i in 0 until minOf(utxos.length(), 30)) {
                        val u = utxos.getJSONObject(i)
                        Row(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
                            Column(Modifier.weight(1f)) {
                                Mono("${u.optString("txid", "").take(14)}…:${u.optInt("vout", 0)}", InkDim, 10)
                                DimText("h${u.optInt("height", 0)}", 10)
                            }
                            Text("%.8f".format(u.optDouble("amount", 0.0)), color = Accent, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun kv(k: String, v: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Text(k, color = InkDim, fontSize = 12.sp, modifier = Modifier.width(110.dp))
        Text(v, color = Color.White, fontSize = 12.sp, fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace)
    }
}
