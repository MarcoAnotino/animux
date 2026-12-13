package com.animux.app.data.downloads

import android.content.Context
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.DatabaseProvider
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.HttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.cache.Cache
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.offline.Download
import androidx.media3.exoplayer.offline.DownloadHelper
import androidx.media3.exoplayer.offline.DownloadManager
import androidx.media3.exoplayer.offline.DownloadRequest
import androidx.media3.exoplayer.scheduler.Requirements
import com.animux.app.data.Stream
import com.animux.app.ui.player.isHls
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.io.IOException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicReference
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Media3 behind [MediaDownloader]. Downloads go straight to the CDN (https only, no cross-protocol
 * redirects) with the provider's Referer/Origin, which a resolving data source adds to every request
 * of the one running download. [manager] is only touched on the main thread.
 */
@OptIn(UnstableApi::class)
class Media3Downloader(
    private val context: Context,
    private val cache: Cache,
    database: DatabaseProvider,
    private val allowMobileData: () -> Boolean,
) : MediaDownloader {
    private val headers = AtomicReference<Map<String, String>>(emptyMap())

    private val http = DefaultHttpDataSource.Factory()
        .setAllowCrossProtocolRedirects(false)
        .setConnectTimeoutMs(15_000)
        .setReadTimeoutMs(30_000)

    /** Adds the active download's headers to every request (one download runs at a time). */
    private val upstream: DataSource.Factory =
        ResolvingDataSource.Factory(http) { spec -> spec.withAdditionalHeaders(headers.get()) }

    val manager = DownloadManager(context, database, cache, upstream, Executors.newFixedThreadPool(2)).apply {
        maxParallelDownloads = 1
        // Nothing runs unless the worker asks: a download left from a killed run has no headers.
        pauseDownloads()
    }

    private fun requirements() =
        Requirements(if (allowMobileData()) Requirements.NETWORK else Requirements.NETWORK_UNMETERED)

    override fun networkReady(): Boolean = requirements().checkRequirements(context)

    override suspend fun download(
        id: String, stream: Stream, meta: DownloadMeta, hd: Boolean, onProgress: (Long, Float) -> Unit,
    ): DownloadOutcome = withContext(Dispatchers.Main) {
        headers.set(buildMap {
            if (stream.referer.isNotEmpty()) put("Referer", stream.referer)
            if (stream.origin.isNotEmpty()) put("Origin", stream.origin)
        })
        manager.requirements = requirements()
        // The queue is the source of truth: an unfinished download that is not this one is leftover.
        manager.currentDownloads
            .filter { it.request.id != id && it.state != Download.STATE_COMPLETED }
            .forEach { manager.removeDownload(it.request.id) }

        val request = try {
            buildRequest(id, stream, meta, hd)
        } catch (e: IOException) {
            return@withContext classify(e)
        }

        val result = CompletableDeferred<DownloadOutcome>()
        val listener = object : DownloadManager.Listener {
            override fun onDownloadChanged(dm: DownloadManager, download: Download, finalException: Exception?) {
                if (download.request.id != id) return
                when (download.state) {
                    Download.STATE_COMPLETED -> result.complete(DownloadOutcome.Done)
                    Download.STATE_FAILED -> result.complete(classify(finalException))
                }
            }

            override fun onDownloadRemoved(dm: DownloadManager, download: Download) {
                if (download.request.id == id) result.complete(DownloadOutcome.Cancelled)
            }
        }
        manager.addListener(listener)
        try {
            manager.addDownload(request)
            manager.resumeDownloads()
            var unmetSince = 0L
            while (!result.isCompleted) {
                delay(1_000)
                val current = manager.currentDownloads.firstOrNull { it.request.id == id }
                if (current != null) {
                    onProgress(current.bytesDownloaded, current.percentDownloaded.coerceAtLeast(0f))
                    if (current.bytesDownloaded > DownloadRules.MAX_EPISODE_BYTES) {
                        manager.removeDownload(id)
                        return@withContext DownloadOutcome.TooBig
                    }
                }
                if (manager.notMetRequirements != 0) {
                    if (unmetSince == 0L) unmetSince = System.currentTimeMillis()
                    if (System.currentTimeMillis() - unmetSince > NETWORK_GRACE_MS) {
                        return@withContext DownloadOutcome.WaitingForNetwork
                    }
                } else {
                    unmetSince = 0L
                }
            }
            result.await()
        } finally {
            manager.removeListener(listener)
            manager.pauseDownloads()
        }
    }

    private suspend fun buildRequest(id: String, stream: Stream, meta: DownloadMeta, hd: Boolean): DownloadRequest {
        val data = meta.toJson()
        if (!isHls(stream)) return DownloadRequest.Builder(id, Uri.parse(stream.url)).setData(data).build()
        val item = MediaItem.Builder().setUri(stream.url).setMimeType(MimeTypes.APPLICATION_M3U8).build()
        val helper = DownloadHelper.Factory()
            .setDataSourceFactory(upstream)
            .setRenderersFactory(DefaultRenderersFactory(context))
            .create(item)
        try {
            suspendCancellableCoroutine { cont ->
                helper.prepare(object : DownloadHelper.Callback {
                    override fun onPrepared(helper: DownloadHelper, tracksInfoAvailable: Boolean) = cont.resume(Unit)
                    override fun onPrepareError(helper: DownloadHelper, e: IOException) = cont.resumeWithException(e)
                })
            }
            val audio = mutableSetOf<String>()
            val text = mutableSetOf<String>()
            for (period in 0 until helper.periodCount) {
                val heights = mutableListOf<Int>()
                for (group in helper.getTracks(period).groups) {
                    for (i in 0 until group.length) {
                        val format = group.getTrackFormat(i)
                        when (group.type) {
                            C.TRACK_TYPE_VIDEO -> if (format.height > 0) heights += format.height
                            C.TRACK_TYPE_AUDIO -> format.language?.let(audio::add)
                            C.TRACK_TYPE_TEXT -> format.language?.let(text::add)
                        }
                    }
                }
                val maxHeight = DownloadRules.pickVideoHeight(heights, hd) ?: Int.MAX_VALUE
                helper.clearTrackSelections(period)
                helper.addTrackSelection(
                    period,
                    DownloadHelper.getDefaultTrackSelectorParameters(context).buildUpon()
                        .setMaxVideoSize(Int.MAX_VALUE, maxHeight)
                        .setForceHighestSupportedBitrate(true)
                        .build(),
                )
            }
            if (audio.isNotEmpty()) helper.addAudioLanguagesToSelection(*audio.toTypedArray())
            helper.addTextLanguagesToSelection(true, *text.toTypedArray())
            return helper.getDownloadRequest(id, data)
        } finally {
            helper.release()
        }
    }

    /** Expired signed URLs answer 403/404/410; anything else is a plain failure. No URLs in messages. */
    private fun classify(e: Throwable?): DownloadOutcome {
        var cause = e
        while (cause != null) {
            if (cause is HttpDataSource.InvalidResponseCodeException) {
                return if (cause.responseCode in EXPIRED_CODES) DownloadOutcome.Expired
                else DownloadOutcome.Failed("el servidor respondió ${cause.responseCode}")
            }
            if (cause is HttpDataSource.HttpDataSourceException) return DownloadOutcome.Failed("falló la conexión")
            cause = cause.cause
        }
        return DownloadOutcome.Failed("falló la descarga")
    }

    override fun remove(id: String) {
        android.os.Handler(android.os.Looper.getMainLooper()).post { manager.removeDownload(id) }
    }

    override fun completedIds(): Set<String> = buildSet {
        manager.downloadIndex.getDownloads(Download.STATE_COMPLETED).use { cursor ->
            while (cursor.moveToNext()) add(cursor.download.request.id)
        }
    }

    /** Completed downloads' metadata (the `DownloadRequest.data` each one was stored with). */
    fun completedMetas(): List<DownloadMeta> = buildList {
        manager.downloadIndex.getDownloads(Download.STATE_COMPLETED).use { cursor ->
            while (cursor.moveToNext()) DownloadMeta.fromJson(cursor.download.request.data)?.let(::add)
        }
    }

    /** Finished downloads with their metadata and size (unreadable metadata is skipped). */
    fun completedEpisodes(): List<DownloadedEpisode> = buildList {
        manager.downloadIndex.getDownloads(Download.STATE_COMPLETED).use { cursor ->
            while (cursor.moveToNext()) {
                val d = cursor.download
                DownloadMeta.fromJson(d.request.data)?.let { add(DownloadedEpisode(it, d.bytesDownloaded)) }
            }
        }
    }

    fun completedDownload(id: String): Download? =
        manager.downloadIndex.getDownload(id)?.takeIf { it.state == Download.STATE_COMPLETED }

    override fun bytesUsed(): Long = cache.cacheSpace

    private companion object {
        val EXPIRED_CODES = setOf(403, 404, 410)
        const val NETWORK_GRACE_MS = 30_000L
    }
}
