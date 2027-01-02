package network.alphacoin.app

import android.app.Application
import network.alphacoin.app.data.AppState

class AlphaApp : Application() {
    lateinit var appState: AppState
        private set

    override fun onCreate() {
        super.onCreate()
        appState = AppState(this)
    }
}
