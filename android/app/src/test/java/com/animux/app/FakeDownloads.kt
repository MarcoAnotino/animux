package com.animux.app

import com.animux.app.data.Mode
import com.animux.app.data.downloads.ActiveDownload
import com.animux.app.data.downloads.DownloadKey
import com.animux.app.data.downloads.DownloadMeta
import com.animux.app.data.downloads.DownloadedEpisode
import com.animux.app.data.downloads.DownloadsGateway
import com.animux.app.data.downloads.DownloadsState
import com.animux.app.data.downloads.QueueEntry
import kotlinx.coroutines.flow.MutableStateFlow

class FakeDownloads : DownloadsGateway {
    override val state = MutableStateFlow(DownloadsState())
    val calls = mutableListOf<String>()
    val enqueued = mutableListOf<Pair<List<DownloadKey>, Map<String, String>>>()
    var done = mutableListOf<DownloadedEpisode>()

    override fun enqueue(keys: List<DownloadKey>, titles: Map<String, String>): Int {
        enqueued += keys to titles
        state.value = state.value.copy(queued = state.value.queued + keys.map { QueueEntry(it, titles[it.seriesId].orEmpty()) })
        return keys.size
    }
    override fun delete(ids: Collection<String>) { calls += "delete:${ids.sorted().joinToString(",")}" }
    override fun cancelSeries(seriesId: String, mode: Mode) { calls += "cancelSeries:$seriesId:${mode.name}" }
    override fun retry(id: String) { calls += "retry:$id" }
    override fun bytesUsed() = done.sumOf { it.bytes }
    override fun completed(): List<DownloadedEpisode> = done.toList()

    fun finish(key: DownloadKey, title: String = "Frieren", bytes: Long = 300_000_000) {
        done += DownloadedEpisode(meta(key, title), bytes)
        state.value = state.value.copy(completed = state.value.completed + key.id)
    }

    fun activate(key: DownloadKey, percent: Float) {
        state.value = state.value.copy(active = ActiveDownload(key.id, "x", 1, percent))
    }

    companion object {
        fun meta(key: DownloadKey, title: String = "Frieren") = DownloadMeta(
            key.seriesId, title, key.mode, key.episode, "", "", key.mode.lang, "ja", "", "", !key.mode.dub,
        )
    }
}
