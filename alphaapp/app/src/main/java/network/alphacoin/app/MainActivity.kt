package network.alphacoin.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import network.alphacoin.app.ui.AlphaNav

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val state = (application as AlphaApp).appState
        setContent {
            AlphaTheme {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = Color(0xFF0A0D14),
                ) {
                    AlphaNav(state)
                }
            }
        }
    }
}

private val DarkColors = darkColorScheme(
    primary = Color(0xFF34E0A1),
    onPrimary = Color(0xFF0A0D14),
    secondary = Color(0xFF5EE6FF),
    background = Color(0xFF0A0D14),
    surface = Color(0xFF131A26),
    surfaceVariant = Color(0xFF1C2333),
    onBackground = Color(0xFFE8EDF7),
    onSurface = Color(0xFFE8EDF7),
    onSurfaceVariant = Color(0xFF8B96AB),
    outline = Color(0xFF2A3550),
)

@Composable
fun AlphaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = DarkColors, content = content)
}
