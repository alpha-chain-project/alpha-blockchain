package network.alphacoin.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import network.alphacoin.app.data.AppState
import network.alphacoin.app.data.AppState.WalletState

@Composable
fun WalletScreen(state: AppState, padding: androidx.compose.foundation.layout.PaddingValues) {
    val wallet by state.wallet.collectAsState()
    val balance by state.balance.collectAsState()
    val hybridBalance by state.hybridBalance.collectAsState()
    val stats by state.stats.collectAsState()
    val tip by state.tip.collectAsState()
    val w = wallet as? WalletState.Ready ?: return

    var showSend by remember { mutableStateOf(false) }
    var showReceive by remember { mutableStateOf(false) }

    Column(
        Modifier
            .fillMaxSize()
            .padding(padding)
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        // header stats
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            StatPill("Height", "%,d".format(tip), Modifier.weight(1f))
            StatPill("Peers", "${stats?.optInt("peers", stats?.optInt("connections", 0) ?: 0) ?: 0}", Modifier.weight(1f))
        }
        Spacer(Modifier.height(16.dp))

        // balances
        SectionCard {
            BigBalance(balance)
            Spacer(Modifier.height(4.dp))
            Text("on alpha1 address", color = InkDim, fontSize = 12.sp)
            if (hybridBalance > 0) {
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Quantum address: ", color = InkDim, fontSize = 13.sp)
                    Text("%.4f ALPHA".format(hybridBalance), color = Accent2, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                }
            }
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = { showSend = true },
                    colors = ButtonDefaults.buttonColors(containerColor = Accent),
                    modifier = Modifier.weight(1f),
                ) { Text("Send", color = Color(0xFF0A0D14), fontWeight = FontWeight.Bold) }
                OutlinedButton(
                    onClick = { showReceive = true },
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Accent2),
                    border = androidx.compose.foundation.BorderStroke(1.dp, Accent2),
                    modifier = Modifier.weight(1f),
                ) { Text("Receive") }
            }
        }
        Spacer(Modifier.height(14.dp))

        CopyableAddr(w.legacyAddr, "ALPHA address (alpha1…)")
        Spacer(Modifier.height(10.dp))
        CopyableAddr(w.hybridAddr, "Quantum-safe address (alpha1…)")
        Spacer(Modifier.height(14.dp))

        SectionCard(title = "Wallet") {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                TextButton(onClick = { state.refreshBalance() }) { Text("Refresh", color = Accent2) }
                TextButton(onClick = {
                    state.logout()
                }) { Text("Lock wallet", color = Danger) }
            }
            DimText("Coins on the quantum address need the hybrid spend path. Both addresses come from the same 12 words.", 11)
        }
        Spacer(Modifier.height(24.dp))
    }

    if (showSend) SendSheet(state, w, onClose = { showSend = false })
    if (showReceive) ReceiveSheet(w, onClose = { showReceive = false })
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SendSheet(state: AppState, w: WalletState.Ready, onClose: () -> Unit) {
    var dest by remember { mutableStateOf("") }
    var amount by remember { mutableStateOf("") }
    var status by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }

    ModalBottomSheet(onDismissRequest = onClose, containerColor = CardBg) {
        Column(Modifier.padding(20.dp).navigationBarsPadding()) {
            Text("Send ALPHA", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(14.dp))
            OutlinedTextField(
                value = dest, onValueChange = { dest = it },
                label = { Text("Destination address") },
                modifier = Modifier.fillMaxWidth(), singleLine = true,
                colors = fieldColors(),
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = amount, onValueChange = { amount = it.filter { c -> c.isDigit() || c == '.' } },
                label = { Text("Amount (ALPHA)") },
                modifier = Modifier.fillMaxWidth(), singleLine = true,
                colors = fieldColors(),
            )
            status?.let {
                Text(it, color = if (it.startsWith("sent")) Accent else Danger, fontSize = 12.sp,
                    modifier = Modifier.padding(top = 8.dp))
            }
            Spacer(Modifier.height(16.dp))
            Button(
                onClick = {
                    val a = amount.toDoubleOrNull()
                    if (dest.isBlank() || a == null || a <= 0) { status = "enter address and amount"; return@Button }
                    busy = true; status = "broadcasting…"
                    state.send(dest.trim(), a) { ok, msg ->
                        busy = false
                        status = if (ok) "sent — $msg" else "failed: $msg"
                        if (ok) { dest = ""; amount = "" }
                    }
                },
                enabled = !busy,
                colors = ButtonDefaults.buttonColors(containerColor = Accent),
                modifier = Modifier.fillMaxWidth(),
            ) { Text(if (busy) "Sending…" else "Send", color = Color(0xFF0A0D14), fontWeight = FontWeight.Bold) }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReceiveSheet(w: WalletState.Ready, onClose: () -> Unit) {
    var tab by remember { mutableStateOf(0) }
    ModalBottomSheet(onDismissRequest = onClose, containerColor = CardBg) {
        Column(Modifier.padding(20.dp).navigationBarsPadding()) {
            Text("Receive ALPHA", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(14.dp))
            TabRow(selectedTabIndex = tab, containerColor = CardBg2) {
                Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("Standard") })
                Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("Quantum") })
            }
            Spacer(Modifier.height(12.dp))
            CopyableAddr(if (tab == 0) w.legacyAddr else w.hybridAddr,
                if (tab == 0) "alpha1 address" else "quantum-safe alpha1 address")
            Spacer(Modifier.height(10.dp))
            Text(
                if (tab == 0) "Standard segwit address — works with all ALPHA wallets."
                else "Post-quantum hybrid address — same 12 words, future-proof spend path.",
                color = InkDim, fontSize = 12.sp,
            )
            Spacer(Modifier.height(20.dp))
        }
    }
}
