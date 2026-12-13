package com.animux.app.data.downloads

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import android.os.StatFs
import android.util.Log
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.cache.NoOpCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadManager
import com.animux.app.BuildConfig
import com.animux.app.DownloadsService
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Mode
import kotlinx.coroutines.flow.StateFlow
import java.io.File

/**
 * Process-wide download state: one cache (a SimpleCache folder may have one instance per process),
 * one Media3 manager, one queue and its worker. Everything lives in app-private storage: media and
 * subtitles under noBackupFilesDir (never backed up), the queue under filesDir.
 * Create on the main thread (the Media3 manager binds to the creating looper).
 */
@OptIn(UnstableApi::class)
class DownloadsRuntime(
    context: Context,
    backend: AnimuxBackend,
    allowMobileData: () -> Boolean,
    hd: () -> Boolean,
) : OfflineCatalog, DownloadsGateway {
    private val app = context.applicationContext
    private val root = File(app.noBackupFilesDir, "downloads")
    private val subsDir = File(root, "subs")
    private val database = StandaloneDatabaseProvider(app)
    val cache = SimpleCache(File(root, "media"), NoOpCacheEvictor(), database)
    private val downloader = Media3Downloader(app, cache, database, allowMobileData)
    private val queue = DownloadQueue(File(app.filesDir, "downloads/queue.json"))
    val worker = DownloadWorker(
        queue, backend, downloader, subsDir,
        freeBytes = { StatFs(app.noBackupFilesDir.path).availableBytes },
        hd = hd,
        log = { if (BuildConfig.DEBUG) Log.i(TAG, it) },
    )

    override val state: StateFlow<DownloadsState> get() = worker.state

    init {
        downloader.manager.addListener(object : DownloadManager.Listener {
            override fun onDownloadRemoved(dm: DownloadManager, download: Download) = worker.refresh()
            override fun onInitialized(dm: DownloadManager) = worker.refresh()
        })
        worker.refresh()
        resumeWhenNetworkReturns()
    }

    /**
     * After "esperando wi-fi" the service stops; this restarts it when a validated network comes back.
     * Registered once for the process (the runtime is a process singleton). If Android refuses the
     * start because the app is in the background, the queue waits for the next app open.
     */
    private fun resumeWhenNetworkReturns() {
        val cm = app.getSystemService(ConnectivityManager::class.java) ?: return
        val main = Handler(Looper.getMainLooper())
        cm.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                if (!caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) return
                main.post { if (worker.shouldResume()) DownloadsService.start(app) }
            }
        })
    }

    /** Queues episodes and starts the service; returns how many were new. */
    override fun enqueue(keys: List<DownloadKey>, titles: Map<String, String>): Int {
        val added = queue.add(keys, titles)
        worker.refresh()
        if (added > 0) DownloadsService.start(app)
        return added
    }

    override fun retry(id: String) {
        queue.retry(id)
        worker.refresh()
        DownloadsService.start(app)
    }

    /** Stops the series' pending and running episodes; finished ones stay. */
    override fun cancelSeries(seriesId: String, mode: Mode) {
        val active = state.value.active?.id?.let(DownloadKey::parse)
        queue.removeSeries(seriesId, mode)
        if (active != null && active.seriesId == seriesId && active.mode == mode) downloader.remove(active.id)
        worker.refresh()
    }

    /** Stops everything pending or running (the notification's "cancelar"). */
    fun cancelAll() {
        val active = state.value.active?.id
        queue.entries().forEach { queue.remove(it.key.id) }
        active?.let(downloader::remove)
        worker.refresh()
    }

    /** Removes episodes entirely: queue entry, media bytes and copied subtitle. */
    override fun delete(ids: Collection<String>) {
        for (id in ids) {
            queue.remove(id)
            downloader.remove(id)
            worker.deleteSubtitle(id)
        }
        worker.refresh()
    }

    override fun bytesUsed(): Long = downloader.bytesUsed() + (subsDir.listFiles()?.sumOf { it.length() } ?: 0L)

    fun completedMetas(): List<DownloadMeta> = downloader.completedMetas()

    override fun completed(): List<DownloadedEpisode> = downloader.completedEpisodes()

    /** Metadata of a finished download, or null when [id] is not downloaded. */
    override fun meta(id: String): DownloadMeta? =
        downloader.completedDownload(id)?.request?.data?.let(DownloadMeta::fromJson)

    override fun episodes(seriesId: String, mode: Mode): List<String> =
        completedMetas().filter { it.seriesId == seriesId && it.mode == mode }.map { it.episode }

    fun completedDownload(id: String): Download? = downloader.completedDownload(id)

    fun hasPendingWork(): Boolean = queue.next() != null

    private companion object {
        const val TAG = "AnimuxDownloads"
    }
}
