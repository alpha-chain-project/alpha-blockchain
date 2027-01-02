package network.alphacoin.app.worker

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import network.alphacoin.app.AlphaApp

/** Periodic (15 min — WorkManager floor) light-node heartbeat so uptime
 *  keeps accruing while the app is closed. The foreground loop in
 *  AppState beats more often while the app is open; the server dedups
 *  beats faster than its expected interval. */
class LightHeartbeatWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val app = applicationContext as? AlphaApp ?: return Result.failure()
        if (!app.appState.lightNodeEnabled()) return Result.success()
        return try {
            app.appState.lightBeatOnce()
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }
}
