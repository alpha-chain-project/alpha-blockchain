package network.alphacoin.app.ui

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import network.alphacoin.app.data.AppState
import network.alphacoin.app.data.AppState.WalletState

@Composable
fun AlphaNav(state: AppState) {
    val wallet by state.wallet.collectAsState()
    val nav = rememberNavController()

    when (wallet) {
        is WalletState.Loading -> LoadingScreen()
        is WalletState.Empty -> {
            OnboardingScreen(state)
        }
        is WalletState.PendingBackup -> {
            BackupScreen(state)
        }
        is WalletState.Error -> {
            ErrorScreen((wallet as WalletState.Error).msg) { state.restore() }
        }
        is WalletState.Ready -> {
            Scaffold(
                modifier = Modifier.fillMaxSize(),
                bottomBar = { BottomTabs(nav) },
            ) { padding ->
                NavHost(
                    navController = nav,
                    startDestination = "wallet",
                    modifier = Modifier.fillMaxSize(),
                ) {
                    composable("wallet") { WalletScreen(state, padding) }
                    composable("market") { MarketScreen(state, padding) }
                    composable("explorer") { ExplorerScreen(state, padding, nav) }
                    composable("mine") { MineScreen(state, padding) }
                    composable("validator") { ValidatorScreen(state, padding) }
                    composable(
                        "tx/{txid}",
                        arguments = listOf(navArgument("txid") { type = NavType.StringType }),
                    ) { back -> TxDetailScreen(state, back.arguments?.getString("txid") ?: "") }
                    composable(
                        "block/{id}",
                        arguments = listOf(navArgument("id") { type = NavType.StringType }),
                    ) { back -> BlockDetailScreen(state, back.arguments?.getString("id") ?: "") }
                    composable(
                        "address/{addr}",
                        arguments = listOf(navArgument("addr") { type = NavType.StringType }),
                    ) { back -> AddressScreen(state, java.net.URLDecoder.decode(back.arguments?.getString("addr") ?: "", "UTF-8")) }
                }
            }
        }
    }
}
