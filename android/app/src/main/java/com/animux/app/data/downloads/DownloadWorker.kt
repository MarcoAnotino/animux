package com.animux.app.data.downloads

import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Reply
import com.animux.app.data.Stream
import com.animux.app.data.isDownloadableUrl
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

    /** How one queue entry ended, for the run loop. */
    private enum class End { NEXT, FAILED, FAILED_CONNECTION, STOP }

    /** The allowed network came back: start a run if one is not going and something waits. */
    fun shouldResume(): Boolean = !_state.value.running && queue.next() != null && downloader.networkReady()

    private fun queued(id: String) = queue.entries().any { it.key.id == id }

    fun refresh() = _state.update { it.copy(queued = queue.entries(), completed = downloader.completedIds()) }

    suspend fun runUntilEmpty() {
        _state.update { it.copy(running = true, message = null) }
        // Entries that just failed for lack of connection; FAILURE_STREAK in a row means the network,
        // not the episodes, is broken: they go back to waiting instead of staying failed.
        val streak = mutableListOf<String>()
        try {
            while (true) {
                refresh()
                val entry = queue.next() ?: break
                if (entry.key.id in downloader.completedIds()) {
                    queue.remove(entry.key.id)
                    continue
                }
                if (!DownloadRules.canStart(freeBytes())) {
                    _state.update { it.copy(message = LOW_SPACE) }
                    break
                }
                if (!downloader.networkReady()) {
                    _state.update { it.copy(message = WAITING_FOR_NETWORK) }
                    break
                }
                when (runEntry(entry)) {
                    End.STOP -> break
                    End.FAILED_CONNECTION -> {
                        streak += entry.key.id
                        if (streak.size >= FAILURE_STREAK) {
                            streak.forEach(queue::retry)
                            _state.update { it.copy(message = CONNECTION_LOST) }
                            break
                        }
                    }
                    End.NEXT, End.FAILED -> streak.clear()
                }
            }
        } finally {
            _state.update { it.copy(running = false, active = null) }
            refresh()
        }
    }

    private suspend fun runEntry(entry: QueueEntry): End {
        val id = entry.key.id
        val label = "${entry.title.ifEmpty { entry.key.seriesId }} ep ${entry.key.episode}"
        var attempt = entry.attempts
        while (true) {
            attempt++
            val result = attemptOnce(entry, label)
            _state.update { it.copy(active = null) }
            var connection = false
            val problem = when (result) {
                is Attempt.Finished -> when (val outcome = result.outcome) {
                    DownloadOutcome.Done -> {
                        // Deleted by the user while it ran: what arrived is not kept.
                        if (!queued(id)) discard(id) else queue.remove(id)
                        return End.NEXT
                    }
                    DownloadOutcome.Cancelled -> { queue.remove(id); subtitleFile(id)?.delete(); return End.NEXT }
                    DownloadOutcome.WaitingForNetwork -> {
                        _state.update { it.copy(message = WAITING_FOR_NETWORK) }
                        return End.STOP
                    }
                    DownloadOutcome.LowSpace -> {
                        _state.update { it.copy(message = LOW_SPACE) }
                        return End.STOP
                    }
                    DownloadOutcome.TooBig -> {
                        downloader.remove(id)
                        return fail(id, label, MAX_ATTEMPTS, "episodio de más de 3 GB", connection = false)
                    }
                    // Another resolve of the same source would bring the same file.
                    DownloadOutcome.Unsupported ->
                        return fail(id, label, MAX_ATTEMPTS, "formato de video no compatible con este teléfono", connection = false)
                    DownloadOutcome.Expired -> "el enlace caducó"
                    is DownloadOutcome.Failed -> { connection = outcome.connection; outcome.message }
                }
                // A resolve that fails outright is as likely the network as the provider.
                is Attempt.Retry -> { connection = true; result.message }
                is Attempt.GiveUp -> return fail(id, label, MAX_ATTEMPTS, result.message, connection = false)
            }
            if (attempt >= MAX_ATTEMPTS) return fail(id, label, attempt, problem, connection)
            log("DOWNLOAD retry id-hash=${hash(id).take(8)} reason=$problem")
        }
    }

    private fun discard(id: String) {
        downloader.remove(id)
        subtitleFile(id)?.delete()
    }

    private fun fail(id: String, label: String, attempts: Int, message: String, connection: Boolean): End {
        queue.markFailed(id, attempts)
        subtitleFile(id)?.delete()
        _state.update { it.copy(message = "$label: $message") }
        return if (connection) End.FAILED_CONNECTION else End.FAILED
    }

    private suspend fun attemptOnce(entry: QueueEntry, label: String): Attempt {
        val key = entry.key
        val stream = when (val r = backend.episode(key.seriesId, key.episode, key.mode, entry.title, AUTO, AUTO)) {
            is Reply.Ok -> r.value
            is Reply.Err -> return Attempt.Retry(r.message)
        }
        if (stream.ext.equals("html", ignoreCase = true)) return Attempt.GiveUp("solo ofrece reproductor web")
        if (!isDownloadableUrl(stream.url)) return Attempt.GiveUp("URL de descarga no segura")
        // Deleted by the user while it resolved: nothing is copied or downloaded.
        if (!queued(key.id)) return Attempt.Finished(DownloadOutcome.Cancelled)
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
            DownloadRules.canContinue(freeBytes())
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
        const val CONNECTION_LOST = "sin conexión: la cola espera"
        const val LOW_SPACE = "poco espacio: libera al menos 1 GB"
        /** Entries in a row that fail for lack of connection before the run pauses the queue. */
        const val FAILURE_STREAK = 3
        private const val AUTO = "auto"
        private val SAFE_EXT = Regex("[a-z0-9]{1,5}")

        fun hash(text: String): String =
            MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
