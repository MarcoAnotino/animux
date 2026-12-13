package com.animux.app.data.downloads

import com.animux.app.data.Stream

/** How one episode's download ended. */
sealed interface DownloadOutcome {
    data object Done : DownloadOutcome
    /** The signed URL stopped working (HTTP 403/404/410): resolve again. */
    data object Expired : DownloadOutcome
    data class Failed(val message: String) : DownloadOutcome
    /** Over [DownloadRules.MAX_EPISODE_BYTES]; the downloader already stopped it. */
    data object TooBig : DownloadOutcome
    /** Removed by the user while running. */
    data object Cancelled : DownloadOutcome
    /** The allowed network (Wi-Fi by default) went away; the bytes so far stay. */
    data object WaitingForNetwork : DownloadOutcome
}

/** The media side of downloads, behind an interface so [DownloadWorker] runs on the JVM. Media3 in production. */
interface MediaDownloader {
    suspend fun download(
        id: String, stream: Stream, meta: DownloadMeta, hd: Boolean, onProgress: (Long, Float) -> Unit,
    ): DownloadOutcome
    fun remove(id: String)
    fun completedIds(): Set<String>
    fun bytesUsed(): Long
    /** Whether the network the settings allow (Wi-Fi, or any with "datos móviles") is up. */
    fun networkReady(): Boolean
}
