package com.animux.app.ui.library

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.LibraryEntry
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.downloads.ActiveDownload
import com.animux.app.data.downloads.DownloadedEpisode
import com.animux.app.data.downloads.QueueEntry
import com.animux.app.data.downloads.DownloadsGateway
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlin.math.roundToInt

enum class LibraryTab(val label: String, val status: String?, val empty: String) {
    VIENDO("viendo", "watching", "$ nada en viendo · empieza uno desde buscar"),
    VER_DESPUES("ver después", "watch_later", "$ nada guardado para ver después"),
    COMPLETADO("completado", "completed", "$ aún no has completado ningún anime"),
    FAVORITOS("favoritos", null, "$ aún no tienes favoritos"),
    ABANDONADO("abandonado", "dropped", "$ nada abandonado"),
    DESCARGAS("descargas", null, "$ nada descargado · mantén presionado un episodio para descargarlo"),
}

/** The four statuses the sheet can move an entry to, with their tab labels. */
val MOVE_TARGETS: List<LibraryTab> = LibraryTab.entries.filter { it.status != null }

/** One series' finished downloads in one mode; [episodes] in numeric order. */
fun groups(done: List<DownloadedEpisode>): List<DownloadGroup> =
    done.groupBy { it.meta.seriesId to it.meta.mode }.map { (k, eps) ->
        DownloadGroup(
            k.first, eps.first().meta.seriesTitle.ifBlank { k.first }, k.second,
            eps.map { it.meta.episode }.distinct()
                .sortedWith(compareBy<String>({ it.toDoubleOrNull() ?: Double.MAX_VALUE }, { it })),
            eps.sumOf { it.bytes },
        )
    }.sortedWith(compareBy<DownloadGroup>({ it.title.lowercase() }, { it.mode.ordinal }))

data class DownloadGroup(val seriesId: String, val title: String, val mode: Mode, val episodes: List<String>, val bytes: Long)

/**
 * Progress bar text. With a known total: [width] blocks, round(seen/total*width) filled, clamped.
 * With a null or zero total there is no bar: just "$seen eps".
 */
fun blocks(seen: Int, total: Int?, width: Int = 20): String {
    if (total == null || total <= 0) return "$seen eps"
    val filled = (seen.toDouble() / total * width).roundToInt().coerceIn(0, width)
    return "█".repeat(filled) + "░".repeat(width - filled)
}

data class LibraryState(
    val entries: List<LibraryEntry> = emptyList(),
    val tab: LibraryTab = LibraryTab.VIENDO,
    val loading: Boolean = true,
    /** The last read failed; previous entries are kept. */
    val error: String? = null,
    val actionError: String? = null,
    val sheetId: String? = null,
    /** The sheet's eliminar button was tapped once. */
    val confirmDelete: Boolean = false,
    val downloadGroups: List<DownloadGroup> = emptyList(),
    /** The running download and what waits, for the block on top of the descargas tab. */
    val downloadActive: ActiveDownload? = null,
    val downloadQueue: List<QueueEntry> = emptyList(),
    val downloadMessage: String? = null,
) {
    private fun inTab(e: LibraryEntry, t: LibraryTab) = when {
        t == LibraryTab.DESCARGAS -> false
        t.status == null -> e.favorite
        else -> e.status == t.status
    }
    val counts: Map<LibraryTab, Int> get() = LibraryTab.entries.associateWith { t ->
        if (t == LibraryTab.DESCARGAS) downloadGroups.sumOf { it.episodes.size } else entries.count { inTab(it, t) }
    }
    val visible: List<LibraryEntry> get() = entries.filter { inTab(it, tab) }
    val sheetEntry: LibraryEntry? get() = sheetId?.let { id -> entries.firstOrNull { it.id == id } }
}

class LibraryViewModel(
    private val backend: AnimuxBackend,
    dispatcher: CoroutineDispatcher,
    private val downloads: DownloadsGateway = DownloadsGateway.NONE,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(LibraryState())
    val state: StateFlow<LibraryState> = _state
    private var loadJob: Job? = null
    private val actions = Mutex()

    init {
        refresh()
        // Downloads need no network: this tab works with the library read failing.
        scope.launch {
            var seen: Set<String>? = null
            downloads.state.collect { d ->
                // The index is read only when the finished set changes, not on every progress tick.
                val groups = if (d.completed == seen) _state.value.downloadGroups else groups(downloads.completed())
                seen = d.completed
                _state.update {
                    it.copy(
                        downloadGroups = groups, downloadActive = d.active,
                        downloadQueue = d.queued.filter { q -> q.key.id != d.active?.id }, downloadMessage = d.message,
                    )
                }
            }
        }
    }

    /** One "all" read; also called when the screen returns to the foreground. */
    fun refresh() {
        loadJob?.cancel()
        loadJob = scope.launch {
            when (val r = backend.library("all")) {
                is Reply.Ok -> _state.update { it.copy(entries = r.value, loading = false, error = null) }
                is Reply.Err -> _state.update { it.copy(loading = false, error = r.message) }
            }
        }
    }

    fun selectTab(tab: LibraryTab) = _state.update { it.copy(tab = tab) }

    fun openSheet(id: String) = _state.update { it.copy(sheetId = id, confirmDelete = false, actionError = null) }

    fun closeSheet() = _state.update { it.copy(sheetId = null, confirmDelete = false) }

    fun move(status: String) = write { id ->
        when (val r = backend.libraryStatus(id, status)) {
            is Reply.Ok -> replace(r.value)
            is Reply.Err -> fail(r.message)
        }
    }

    fun toggleFavorite() = write { id ->
        val current = _state.value.entries.firstOrNull { it.id == id } ?: return@write
        when (val r = backend.libraryFavorite(id, !current.favorite)) {
            is Reply.Ok -> replace(r.value)
            is Reply.Err -> fail(r.message)
        }
    }

    /** First call arms the confirmation, the second deletes (the row stays until the backend confirms). */
    fun remove() {
        val s = _state.value
        if (s.sheetId == null) return
        if (!s.confirmDelete) { _state.update { it.copy(confirmDelete = true) }; return }
        write { id ->
            when (val r = backend.libraryRemove(id)) {
                is Reply.Ok -> _state.update {
                    it.copy(entries = it.entries.filterNot { e -> e.id == id }, sheetId = null, confirmDelete = false, actionError = null)
                }
                is Reply.Err -> fail(r.message)
            }
        }
    }

    private fun write(block: suspend (String) -> Unit) {
        val id = _state.value.sheetId ?: return
        scope.launch { actions.withLock { block(id) } }
    }

    private fun replace(updated: LibraryEntry) = _state.update {
        it.copy(
            entries = it.entries.map { e -> if (e.id == updated.id) updated else e },
            sheetId = null, confirmDelete = false, actionError = null,
        )
    }

    private fun fail(message: String) = _state.update { it.copy(actionError = message, confirmDelete = false) }

    /** Stops what is pending for the series in that mode, then removes its finished episodes. */
    fun deleteDownloadedSeries(seriesId: String, mode: Mode) {
        downloads.cancelSeries(seriesId, mode)
        val ids = downloads.completed().map { it.meta }.filter { it.seriesId == seriesId && it.mode == mode }.map { it.key.id }
        if (ids.isNotEmpty()) downloads.delete(ids)
    }

    fun deleteDownloadedEpisode(id: String) = downloads.delete(listOf(id))

    /** Cancels one queued or running episode (same as deleting it: nothing of it is kept). */
    fun cancelDownload(id: String) = downloads.delete(listOf(id))

    fun retryDownload(id: String) = downloads.retry(id)

    override fun onCleared() { scope.cancel() }
}
