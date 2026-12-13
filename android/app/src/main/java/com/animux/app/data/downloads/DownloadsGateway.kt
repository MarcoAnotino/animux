package com.animux.app.data.downloads

import com.animux.app.data.Mode
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** "1.3 GB": one decimal, decimal gigabytes (as the phone's storage screen counts). */
fun gigabytes(bytes: Long): String = String.format(java.util.Locale.ROOT, "%.1f GB", bytes / 1_000_000_000.0)

/** A finished download and the bytes it takes. */
data class DownloadedEpisode(val meta: DownloadMeta, val bytes: Long)

/** What screens may do with downloads; [DownloadsRuntime] in production, a fake in tests. */
interface DownloadsGateway {
    val state: StateFlow<DownloadsState>
    /** Returns how many episodes were newly queued. */
    fun enqueue(keys: List<DownloadKey>, titles: Map<String, String>): Int
    fun delete(ids: Collection<String>)
    fun cancelSeries(seriesId: String, mode: Mode)
    fun retry(id: String)
    fun bytesUsed(): Long
    fun completed(): List<DownloadedEpisode>

    companion object {
        val NONE = object : DownloadsGateway {
            override val state: StateFlow<DownloadsState> = MutableStateFlow(DownloadsState())
            override fun enqueue(keys: List<DownloadKey>, titles: Map<String, String>) = 0
            override fun delete(ids: Collection<String>) {}
            override fun cancelSeries(seriesId: String, mode: Mode) {}
            override fun retry(id: String) {}
            override fun bytesUsed() = 0L
            override fun completed(): List<DownloadedEpisode> = emptyList()
        }
    }
}
