package com.animux.app.data.downloads

import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Reply
import com.animux.app.data.Stream
import com.animux.app.data.isHttpsUrl
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import java.io.File
import java.io.IOException
import java.security.MessageDigest

data class ActiveDownload(val id: String, val title: String, val bytes: Long, val percent: Float)

/** What the UI shows: the running episode, what waits, what is done, and the last problem. */
data class DownloadsState(
    val active: ActiveDownload? = null,
    val queued: List<QueueEntry> = emptyList(),
    val completed: Set<String> = emptySet(),
    val message: String? = null,
    val running: Boolean = false,
)

/**
 * Works through the [queue] one episode at a time. Signed stream URLs expire, so each episode is
 * resolved with `episode()` right before its download, never ahead. A failed episode gets one more
 * try with a fresh resolve; then it is marked failed and the queue moves on. Low space or no allowed
 * network stops the run and leaves the queue as it is.
 */
class DownloadWorker(
    private val queue: DownloadQueue,
    private val backend: AnimuxBackend,
    private val downloader: MediaDownloader,
    private val subsDir: File,
    private val freeBytes: () -> Long,
    private val hd: () -> Boolean,
    private val log: (String) -> Unit = {},
) {
    private val _state = MutableStateFlow(DownloadsState())
    val state: StateFlow<DownloadsState> = _state

    private sealed interface Attempt {
        data class Finished(val outcome: DownloadOutcome) : Attempt
        /** Worth one more try with a fresh resolve. */
        data class Retry(val message: String) : Attempt
        /** Retrying cannot help (unsafe URL, web-player-only source). */
        data class GiveUp(val message: String) : Attempt
    }

    fun refresh() = _state.update { it.copy(queued = queue.entries(), completed = downloader.completedIds()) }

    suspend fun runUntilEmpty() {
        _state.update { it.copy(running = true, message = null) }
        try {
            while (true) {
                refresh()
                val entry = queue.next() ?: break
                if (entry.key.id in downloader.completedIds()) {
                    queue.remove(entry.key.id)
                    continue
                }
                if (!DownloadRules.canStart(freeBytes())) {
                    _state.update { it.copy(message = "poco espacio: libera al menos 1 GB") }
                    break
                }
                if (!downloader.networkReady()) {
                    _state.update { it.copy(message = WAITING_FOR_NETWORK) }
                    break
                }
                if (!runEntry(entry)) break
            }
        } finally {
            _state.update { it.copy(running = false, active = null) }
            refresh()
        }
    }

    /** Returns false when the whole run must stop (network gone). */
    private suspend fun runEntry(entry: QueueEntry): Boolean {
        val id = entry.key.id
        val label = "${entry.title.ifEmpty { entry.key.seriesId }} ep ${entry.key.episode}"
        var attempt = entry.attempts
        while (true) {
            attempt++
            val result = attemptOnce(entry, label)
            _state.update { it.copy(active = null) }
            val problem = when (result) {
                is Attempt.Finished -> when (val outcome = result.outcome) {
                    DownloadOutcome.Done -> { queue.remove(id); return true }
                    DownloadOutcome.Cancelled -> { queue.remove(id); return true }
                    DownloadOutcome.WaitingForNetwork -> {
                        _state.update { it.copy(message = WAITING_FOR_NETWORK) }
                        return false
                    }
                    DownloadOutcome.TooBig -> {
                        downloader.remove(id)
                        return fail(id, label, MAX_ATTEMPTS, "episodio de más de 3 GB")
                    }
                    DownloadOutcome.Expired -> "el enlace caducó"
                    is DownloadOutcome.Failed -> outcome.message
                }
                is Attempt.Retry -> result.message
                is Attempt.GiveUp -> return fail(id, label, MAX_ATTEMPTS, result.message)
            }
            if (attempt >= MAX_ATTEMPTS) return fail(id, label, attempt, problem)
            log("DOWNLOAD retry id-hash=${hash(id).take(8)} reason=$problem")
        }
    }

    private fun fail(id: String, label: String, attempts: Int, message: String): Boolean {
        queue.markFailed(id, attempts)
        subtitleFile(id)?.delete()
        _state.update { it.copy(message = "$label: $message") }
        return true
    }

    private suspend fun attemptOnce(entry: QueueEntry, label: String): Attempt {
        val key = entry.key
        val stream = when (val r = backend.episode(key.seriesId, key.episode, key.mode, entry.title, AUTO, AUTO)) {
            is Reply.Ok -> r.value
            is Reply.Err -> return Attempt.Retry(r.message)
        }
        if (stream.ext.equals("html", ignoreCase = true)) return Attempt.GiveUp("solo ofrece reproductor web")
        if (!isHttpsUrl(stream.url)) return Attempt.GiveUp("URL de descarga no segura")
        val subtitle = copySubtitle(key.id, stream)
        val meta = DownloadMeta(
            seriesId = key.seriesId, seriesTitle = entry.title, mode = key.mode, episode = key.episode,
            subtitlePath = subtitle?.first.orEmpty(), subtitleMime = subtitle?.second.orEmpty(),
            subtitleLang = key.mode.lang, audioLang = stream.audioLang,
            referer = stream.referer, origin = stream.origin, subtitlesByDefault = !key.mode.dub,
        )
        _state.update { it.copy(active = ActiveDownload(key.id, label, 0, 0f)) }
        val outcome = downloader.download(key.id, stream, meta, hd()) { bytes, percent ->
            _state.update { it.copy(active = ActiveDownload(key.id, label, bytes, percent)) }
        }
        return Attempt.Finished(outcome)
    }

    /**
     * Copies the subtitle Python cached into [subsDir] under a name built from the download id's hash
     * (never the title). A missing subtitle does not stop the video download.
     */
    private suspend fun copySubtitle(id: String, stream: Stream): Pair<String, String>? {
        if (stream.subtitleUrl.isEmpty()) return null
        val cached = when (val r = backend.subtitle(stream.subtitleUrl, stream.referer, stream.origin)) {
            is Reply.Ok -> r.value
            is Reply.Err -> { log("DOWNLOAD subtitle error"); return null }
        }
        val ext = File(cached.path).extension.lowercase().takeIf { it.matches(SAFE_EXT) } ?: "sub"
        return try {
            subsDir.mkdirs()
            subtitleFile(id)?.delete()
            val target = File(subsDir, "${hash(id).take(32)}.$ext")
            val tmp = File(subsDir, "${target.name}.tmp")
            File(cached.path).copyTo(tmp, overwrite = true)
            if (!tmp.renameTo(target)) throw IOException("rename failed")
            target.path to cached.mime
        } catch (e: IOException) {
            log("DOWNLOAD subtitle copy failed: ${e.javaClass.simpleName}")
            null
        }
    }

    /** Deletes the subtitle copied for [id], if any. */
    fun deleteSubtitle(id: String) {
        subtitleFile(id)?.delete()
    }

    /** The copied subtitle for [id], whatever its extension. */
    private fun subtitleFile(id: String): File? {
        val prefix = hash(id).take(32) + "."
        return subsDir.listFiles()?.firstOrNull { it.name.startsWith(prefix) && !it.name.endsWith(".tmp") }
    }

    companion object {
        const val MAX_ATTEMPTS = 2
        const val WAITING_FOR_NETWORK = "esperando wi-fi"
        private const val AUTO = "auto"
        private val SAFE_EXT = Regex("[a-z0-9]{1,5}")

        fun hash(text: String): String =
            MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
