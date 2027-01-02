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
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import network.alphacoin.app.data.AppState

@Composable
fun BackupScreen(state: AppState) {
    val w by state.wallet.collectAsState()
    val p = w as? AppState.WalletState.PendingBackup ?: return
    var revealed by remember { mutableStateOf(false) }
    Column(
        Modifier
            .fillMaxSize()
            .background(androidx.compose.ui.graphics.Color(0xFF0A0D14))
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(48.dp))
        Text("Backup your wallet", color = Accent, fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(12.dp))
        Text(
            "Write down these 12 words in order. They are the only way to recover your wallet. Never share them with anyone.",
            color = InkDim, fontSize = 13.sp, textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(20.dp))
        if (revealed) {
            SectionCard {
                Text(
                    p.mnemonic,
                    fontFamily = FontFamily.Monospace,
                    fontSize = 16.sp,
                    color = androidx.compose.ui.graphics.Color.White,
                    lineHeight = 28.sp,
                )
            }
        } else {
            Button(
                onClick = { revealed = true },
                colors = ButtonDefaults.buttonColors(containerColor = CardBg2),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Tap to reveal recovery phrase", color = Accent2) }
        }
        Spacer(Modifier.height(20.dp))
        Button(
            onClick = { state.confirmBackup() },
            enabled = revealed,
            colors = ButtonDefaults.buttonColors(containerColor = Accent),
            modifier = Modifier.fillMaxWidth(),
        ) { Text("I saved it — continue", color = androidx.compose.ui.graphics.Color(0xFF0A0D14)) }
        Spacer(Modifier.height(20.dp))
        TextButton(onClick = { state.logout() }) {
            Text("Start over", color = Danger)
        }
        Spacer(Modifier.height(40.dp))
    }
}

@Composable
fun OnboardingScreen(state: AppState) {
    var tab by remember { mutableStateOf(0) } // 0=create 1=import
    var phrase by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }

    Column(
        Modifier
            .fillMaxSize()
            .background(androidx.compose.ui.graphics.Color(0xFF0A0D14))
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(48.dp))
        Text("ALPHA", color = Accent, fontSize = 34.sp, fontWeight = FontWeight.Bold)
        Text("Blockchain wallet", color = InkDim, fontSize = 14.sp)
        Spacer(Modifier.height(32.dp))

        TabRow(selectedTabIndex = tab, containerColor = CardBg) {
            Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("Create") })
            Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("Restore") })
        }
        Spacer(Modifier.height(16.dp))
        if (tab == 0) {
            Text(
                "Create a new wallet. You will get a 12-word recovery phrase — write it down and keep it safe. Anyone with these words can spend your coins.",
                color = InkDim, fontSize = 13.sp, textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(16.dp))
            Button(
                onClick = {
                    busy = true
                    state.createWallet()
                },
                enabled = !busy,
                colors = ButtonDefaults.buttonColors(containerColor = Accent),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Create wallet", color = androidx.compose.ui.graphics.Color(0xFF0A0D14)) }
        } else {
            OutlinedTextField(
                value = phrase,
                onValueChange = { phrase = it; error = null },
                label = { Text("12-word recovery phrase") },
                modifier = Modifier.fillMaxWidth().heightIn(min = 140.dp),
                minLines = 4,
            )
            error?.let { Text(it, color = Danger, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp)) }
            Spacer(Modifier.height(12.dp))
            Button(
                onClick = {
                    busy = true; error = null
                    state.importWallet(phrase)
                },
                enabled = !busy && phrase.isNotBlank(),
                colors = ButtonDefaults.buttonColors(containerColor = Accent),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Restore wallet", color = androidx.compose.ui.graphics.Color(0xFF0A0D14)) }
        }
        Spacer(Modifier.height(40.dp))
    }
}
