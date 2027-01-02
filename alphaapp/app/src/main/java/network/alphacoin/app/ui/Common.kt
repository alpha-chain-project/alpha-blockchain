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
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavHostController
import androidx.navigation.compose.currentBackStackEntryAsState
import network.alphacoin.app.data.AppState
import network.alphacoin.app.data.AppState.WalletState

val Accent = Color(0xFF34E0A1)
val Accent2 = Color(0xFF5EE6FF)
val CardBg = Color(0xFF131A26)
val CardBg2 = Color(0xFF1C2333)
val InkDim = Color(0xFF8B96AB)
val InkFaint = Color(0xFF5A6478)
val Danger = Color(0xFFFF5D6C)

@Composable
fun LoadingScreen() {
    Box(Modifier.fillMaxSize().background(Color(0xFF0A0D14)), contentAlignment = Alignment.Center) {
        CircularProgressIndicator(color = Accent)
    }
}

@Composable
fun ErrorScreen(msg: String, onRetry: () -> Unit) {
    Column(
        Modifier.fillMaxSize().background(Color(0xFF0A0D14)).padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Text("Wallet error", color = Color.White, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Text(msg, color = InkDim, textAlign = TextAlign.Center, modifier = Modifier.padding(vertical = 12.dp))
        Button(onClick = onRetry, colors = ButtonDefaults.buttonColors(containerColor = Accent)) {
            Text("Retry", color = Color(0xFF0A0D14))
        }
    }
}

@Composable
fun BottomTabs(nav: NavHostController) {
    val items = listOf(
        "wallet" to "Wallet",
        "market" to "Market",
        "explorer" to "Explorer",
        "mine" to "Network",
        "validator" to "Validator",
    )
    NavigationBar(containerColor = Color(0xFF0D1119)) {
        val backStack by nav.currentBackStackEntryAsState()
        val current = backStack?.destination?.route
        for ((route, label) in items) {
            NavigationBarItem(
                selected = current == route,
                onClick = { nav.navigate(route) { popUpTo("wallet") { saveState = true }; launchSingleTop = true; restoreState = true } },
                icon = {},
                label = { Text(label, fontSize = 11.sp) },
                colors = NavigationBarItemDefaults.colors(
                    selectedIconColor = Accent,
                    selectedTextColor = Accent,
                    unselectedIconColor = InkDim,
                    unselectedTextColor = InkDim,
                    indicatorColor = CardBg2,
                ),
            )
        }
    }
}

@Composable
fun SectionCard(title: String? = null, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = CardBg),
    ) {
        Column(Modifier.padding(16.dp)) {
            if (title != null) {
                Text(title, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
                Spacer(Modifier.height(10.dp))
            }
            content()
        }
    }
}

@Composable
fun Mono(text: String, color: Color = Color.White, size: Int = 13) {
    Text(text, color = color, fontFamily = FontFamily.Monospace, fontSize = size.sp)
}

@Composable
fun DimText(text: String, size: Int = 12) {
    Text(text, color = InkDim, fontSize = size.sp)
}

@Composable
fun BigBalance(alfa: Double) {
    Text(
        "%.4f".format(alfa),
        color = Color.White,
        fontSize = 40.sp,
        fontWeight = FontWeight.Bold,
    )
    Text("ALPHA", color = InkDim, fontSize = 13.sp)
}

@Composable
fun CopyableAddr(addr: String, label: String) {
    var copied by remember { mutableStateOf(false) }
    val ctx = androidx.compose.ui.platform.LocalContext.current
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .background(CardBg2, RoundedCornerShape(10.dp))
            .padding(12.dp),
    ) {
        Column(Modifier.weight(1f)) {
            Text(label, color = InkDim, fontSize = 11.sp)
            Mono(addr, Color.White, 12)
        }
        TextButton(onClick = {
            val cm = ctx.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
            cm.setPrimaryClip(android.content.ClipData.newPlainText("address", addr))
            copied = true
        }) {
            Text(if (copied) "Copied" else "Copy", color = Accent2, fontSize = 12.sp)
        }
    }
}

@Composable
fun StatPill(label: String, value: String, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .background(CardBg2, RoundedCornerShape(10.dp))
            .padding(horizontal = 14.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(value, color = Accent, fontWeight = FontWeight.Bold, fontSize = 16.sp)
        Text(label, color = InkDim, fontSize = 11.sp)
    }
}

@Composable
fun walletReady(state: AppState): WalletState.Ready? =
    state.wallet.collectAsState().value as? WalletState.Ready

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedTextColor = Color.White,
    unfocusedTextColor = Color.White,
    focusedBorderColor = Accent,
    unfocusedBorderColor = Color(0xFF2A3550),
    cursorColor = Accent,
)
