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
import network.alphacoin.app.data.AppState.WalletState
import org.json.JSONObject

/** Validator status + Delegated Stake (bond ALPHA to a validator, earn
 *  ~80% of its rewards via OP_CLAIMD). Read-mostly; writes go through
 *  the same failover API as sends. */
@Composable
fun ValidatorScreen(state: AppState, padding: PaddingValues) {
    val scope = rememberCoroutineScope()
    var pos by remember { mutableStateOf<JSONObject?>(null) }
    var bonds by remember { mutableStateOf<JSONObject?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(true) }

    // delegate form state
    var amt by remember { mutableStateOf("") }
    var valAddr by remember { mutableStateOf("") }
    var blocks by remember { mutableStateOf("1000") }

    fun load() {
        scope.launch {
            loading = true; err = null
            try {
                pos = state.api.pos()
                val w = state.wallet.value as? WalletState.Ready
                if (w != null) {
                    try { bonds = state.myBonds() } catch (_: Exception) {}
                }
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
            Text("Validator & Stake", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            TextButton(onClick = { load() }) { Text("Refresh", color = Accent2) }
        }
        if (loading) CircularProgressIndicator(color = Accent)
        err?.let { Text(it, color = Danger, fontSize = 12.sp) }
        if (status.isNotEmpty()) Text(status, color = Accent, fontSize = 12.sp)

        val p = pos
        if (p != null) {
            val info = p.optJSONObject("info")
            SectionCard(title = "Network finality") {
                kv2("Enabled", if (info?.optBoolean("enabled", false) == true) "yes" else "no")
                kv2("Chain height", "${info?.optInt("chain_height", info?.optInt("height", 0) ?: 0)}")
                kv2("Finalized", "${p.optInt("finalized_count", 0)} checkpoints")
            }
            val vals = p.optJSONArray("validators")
            if (vals != null && vals.length() > 0) {
                SectionCard(title = "Validators (${vals.length()})") {
                    for (i in 0 until minOf(vals.length(), 15)) {
                        val v = vals.getJSONObject(i)
                        val pkh = v.optString("pkh", "")
                        Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
                            Mono(pkh.take(16) + "…", Color.White, 12)
                            DimText(
                                buildString {
                                    append("bond ")
                                    append(v.optDouble("bond", v.optDouble("weight", 0.0)))
                                    append(" ALPHA")
                                    if (v.optBoolean("slashed", false)) append("  · SLASHED")
                                }, 11,
                            )
                        }
                    }
                }
            }
        }

        // ---- my delegated stake ----
        val b = bonds
        if (b != null) {
            val rewards = b.optDouble("delegator_rewards_alpha", 0.0)
            val arr = b.optJSONArray("bonds")
            SectionCard(title = "My delegated stake") {
                kv2("Accrued rewards", "%.6f ALPHA".format(rewards))
                if (arr != null && arr.length() > 0) {
                    for (i in 0 until arr.length()) {
                        val bd = arr.getJSONObject(i)
                        DimText(
                            "%.4f ALPHA · unlock %d · %s".format(
                                bd.optDouble("amount_alpha", 0.0),
                                bd.optInt("unlock_height", 0),
                                if (bd.optBoolean("matured", false)) "ready" else "${bd.optInt("blocks_left", 0)} blocks left",
                            ), 12,
                        )
                    }
                } else {
                    DimText("No delegated bonds yet", 12)
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (rewards > 0) {
                        Button(onClick = {
                            status = "claiming…"
                            state.claimDelegated { ok, msg -> status = if (ok) "✓ $msg" else "✗ $msg"; if (ok) load() }
                        }, colors = ButtonDefaults.buttonColors(containerColor = Accent)) { Text("Claim rewards", fontSize = 12.sp) }
                    }
                    Button(onClick = {
                        status = "withdrawing…"
                        state.withdrawBonds { ok, msg -> status = if (ok) "✓ $msg" else "✗ $msg"; if (ok) load() }
                    }, colors = ButtonDefaults.buttonColors(containerColor = Accent2)) { Text("Withdraw matured", fontSize = 12.sp) }
                }
            }
        }

        // ---- delegate form ----
        SectionCard(title = "Delegate stake") {
            OutlinedTextField(amt, { amt = it }, label = { Text("Amount (ALPHA, min 100)") },
                modifier = Modifier.fillMaxWidth(), singleLine = true, colors = fieldColors(),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal))
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(valAddr, { valAddr = it }, label = { Text("Validator address (alpha1…)") },
                modifier = Modifier.fillMaxWidth(), singleLine = true, colors = fieldColors())
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(blocks, { blocks = it.filter { c -> c.isDigit() } }, label = { Text("Lock blocks (~120s each)") },
                modifier = Modifier.fillMaxWidth(), singleLine = true, colors = fieldColors(),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number))
            Spacer(Modifier.height(8.dp))
            Text(
                "Bond is slashable if the validator misbehaves. You earn ~80% of rewards " +
                "from delegated weight; claim anytime via OP_CLAIMD. Withdraw after unlock.",
                color = InkDim, fontSize = 11.sp,
            )
            Spacer(Modifier.height(8.dp))
            Button(
                onClick = {
                    val a = amt.toDoubleOrNull()
                    val bl = blocks.toIntOrNull()
                    if (a == null || bl == null || valAddr.isBlank()) { status = "fill amount, validator address and blocks"; return@Button }
                    status = "delegating…"
                    state.delegateStake(a, valAddr.trim(), bl) { ok, msg ->
                        status = if (ok) "✓ $msg" else "✗ $msg"
                        if (ok) { amt = ""; valAddr = ""; load() }
                    }
                },
                enabled = state.wallet.value is WalletState.Ready,
                colors = ButtonDefaults.buttonColors(containerColor = Accent),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Delegate stake") }
        }
        Spacer(Modifier.height(24.dp))
    }
}
