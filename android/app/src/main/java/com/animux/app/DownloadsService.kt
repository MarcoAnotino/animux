package com.animux.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.animux.app.data.downloads.DownloadsState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

/**
 * Keeps the process alive while the download queue has work (Android stops background work when the
 * screen goes off). Not exported; dataSync type. The notification hides the episode title on the lock
 * screen (VISIBILITY_PRIVATE with a title-less public version).
 */
class DownloadsService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var work: Job? = null
    private val runtime get() = (application as AnimuxApplication).downloads

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        ensureChannel()
        try {
            ServiceCompat.startForeground(
                this, NOTIFICATION_ID, notification(runtime.state.value),
                if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0,
            )
        } catch (e: IllegalStateException) {
            // ForegroundServiceStartNotAllowedException (background start, or Android 15's daily
            // dataSync limit used up): stop; the queue stays for the next app open.
            Log.w(TAG, "foreground start refused: ${e.javaClass.simpleName}")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        if (intent?.action == ACTION_CANCEL) runtime.cancelAll()
        if (work?.isActive != true) {
            work = scope.launch {
                val updates = launch {
                    runtime.state.collectLatest { state ->
                        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification(state))
                    }
                }
                runtime.worker.runUntilEmpty()
                updates.cancel()
                ServiceCompat.stopForeground(this@DownloadsService, ServiceCompat.STOP_FOREGROUND_REMOVE)
                stopSelf()
            }
        }
        return START_NOT_STICKY
    }

    /** Android 15 limits dataSync services to 6 h a day; stop cleanly, the queue stays for next time. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        work?.cancel()
        stopSelf()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun ensureChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        if (manager.getNotificationChannel(CHANNEL) == null) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, "descargas", NotificationManager.IMPORTANCE_LOW).apply {
                    lockscreenVisibility = Notification.VISIBILITY_PRIVATE
                },
            )
        }
    }

    private fun notification(state: DownloadsState): Notification {
        val cancel = PendingIntent.getService(
            this, 0, Intent(this, DownloadsService::class.java).setAction(ACTION_CANCEL),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val open = packageManager.getLaunchIntentForPackage(packageName)?.let {
            PendingIntent.getActivity(this, 0, it, PendingIntent.FLAG_IMMUTABLE)
        }
        val active = state.active
        val waiting = state.queued.count { !it.failed }
        val publicVersion = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle("animux · descargando")
            .build()
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(active?.title ?: "preparando descarga…")
            .setContentText(if (waiting > 1) "${waiting - 1} en cola" else null)
            .setProgress(100, active?.percent?.toInt() ?: 0, active == null)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion)
            .setContentIntent(open)
            .addAction(0, "cancelar", cancel)
            .build()
    }

    companion object {
        private const val TAG = "AnimuxDownloads"
        private const val CHANNEL = "descargas"
        private const val NOTIFICATION_ID = 41
        private const val ACTION_CANCEL = "com.animux.app.downloads.CANCEL"

        /** Returns false when Android refuses the start (app in the background); the queue keeps waiting. */
        fun start(context: Context): Boolean = try {
            ContextCompat.startForegroundService(context, Intent(context, DownloadsService::class.java))
            true
        } catch (e: IllegalStateException) {
            Log.w(TAG, "start refused: ${e.javaClass.simpleName}")
            false
        }
    }
}
