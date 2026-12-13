package com.animux.app.ui.episodes

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.LibraryEntry
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Resume
import com.animux.app.data.ServerOption
import com.animux.app.data.SourceOption
import com.animux.app.data.libraryTotal
import com.animux.app.ui.ContinuePoint
import com.animux.app.ui.continuePoint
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

enum class CellState { WATCHED, PARTIAL, NEW }

data class EpisodeCell(val number: String, val state: CellState)

/** Episode numbers stay strings ("12.5"); the facade's order is kept. */
fun cells(numbers: List<String>, entry: LibraryEntry?): List<EpisodeCell> =
    numbers.distinct().map {
        EpisodeCell(
            it,
            when {
                entry == null -> CellState.NEW
                it in entry.watchedEpisodes -> CellState.WATCHED
                it in entry.progress -> CellState.PARTIAL
                else -> CellState.NEW
            },
        )
    }

/** Where the "seguir" button goes; see [continuePoint]. Without a loaded grid the list is unknown. */
fun seguirPoint(cells: List<EpisodeCell>, entry: LibraryEntry?): ContinuePoint? =
    continuePoint(entry, cells.map { it.number }.takeIf { it.isNotEmpty() })

/** Episode the "seguir" button opens, or null for no button. */
fun seguirTarget(cells: List<EpisodeCell>, entry: LibraryEntry?): String? = seguirPoint(cells, entry)?.episode

const val AUTO = "auto"

data class EpisodesState(
    val title: String,
    val mode: Mode,
    val episodes: List<EpisodeCell> = emptyList(),
    val entry: LibraryEntry? = null,
    val loading: Boolean = true,
    val error: String? = null,
    val sources: List<SourceOption>? = null,
    val sourcesLoading: Boolean = false,
    val sourcesError: String? = null,
    val selectedSource: String = AUTO,
    val selectedSourceLabel: String = AUTO,
    val servers: List<ServerOption>? = null,
    val serversLoading: Boolean = false,
    val serversError: String? = null,
    val selectedServer: String = AUTO,
    val selectedServerLabel: String = AUTO,
    /** No stream has resolved on this screen, so there is never a measurement here. */
    val cdnLine: String = cdnLine(0.0, 0.0),
    val status: String = "",
    val actionError: String? = null,
    /** The last library read failed; the previous entry is kept. */
    val libraryError: String? = null,
) {
    private val seguirPoint: ContinuePoint? get() = seguirPoint(episodes, entry)
    val seguir: String? get() = seguirPoint?.episode
    /** Non-null only when "seguir" reopens an unfinished episode: its time goes on the button. */
    val seguirResume: Resume? get() = seguirPoint?.resume
    val watchedCount: Int get() = episodes.count { it.state == CellState.WATCHED }
}

class EpisodesViewModel(
    private val backend: AnimuxBackend,
    private val id: String,
    private val title: String,
    private val mode: Mode,
    dispatcher: CoroutineDispatcher,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(EpisodesState(title, mode, status = "$ episodios · ${mode.label} · cargando…"))
    val state: StateFlow<EpisodesState> = _state
    private var numbers: List<String> = emptyList()
    private var loadJob: Job? = null
    private var entryJob: Job? = null
    // Taps are serialized so each action reads the entry the previous one wrote.
    private val actions = Mutex()

    init { retry() }

    fun retry() {
        loadJob?.cancel()
        _state.update { it.copy(loading = true, error = null) }
        loadJob = scope.launch {
            val reply = backend.episodes(id, mode, title)
            val library = readEntry()
            when (reply) {
                is Reply.Ok -> {
                    numbers = reply.value
                    _state.update { applyLibrary(it, library).copy(loading = false, error = null) }
                }
                is Reply.Err -> _state.update { applyLibrary(it, library).copy(loading = false, error = reply.message) }
            }
        }
    }

    /** Reload the library entry (called when the screen returns to the foreground). */
    fun refresh() {
        if (_state.value.loading) return
        entryJob?.cancel()
        entryJob = scope.launch {
            val library = readEntry()
            _state.update { applyLibrary(it, library) }
        }
    }

    /** Ok(null) = read fine, show not in the library; Err = read failed. */
    private suspend fun readEntry(): Reply<LibraryEntry?> = when (val r = backend.library("all")) {
        is Reply.Ok -> Reply.Ok(r.value.firstOrNull { it.id == id })
        is Reply.Err -> r
    }

    /** A failed read keeps the previous entry (and its cells) and reports the error. */
    private fun applyLibrary(s: EpisodesState, library: Reply<LibraryEntry?>): EpisodesState = when (library) {
        is Reply.Ok -> s.copy(entry = library.value, episodes = cells(numbers, library.value), libraryError = null)
        is Reply.Err -> s.copy(episodes = cells(numbers, s.entry), libraryError = library.message)
    }

    private fun probeNumber(): String? = _state.value.seguir ?: numbers.firstOrNull()

    fun openSources() {
        val s = _state.value
        if (s.sources != null || s.sourcesLoading) return
        val number = probeNumber() ?: return
        _state.update { it.copy(sourcesLoading = true, sourcesError = null) }
        scope.launch {
            when (val r = backend.sources(id, number, mode, title)) {
                is Reply.Ok -> _state.update { it.copy(sources = r.value, sourcesLoading = false) }
                is Reply.Err -> _state.update { it.copy(sourcesError = r.message, sourcesLoading = false) }
            }
        }
    }

    fun openServers() {
        val s = _state.value
        if (s.servers != null || s.serversLoading) return
        val number = probeNumber() ?: return
        val source = s.selectedSource
        _state.update { it.copy(serversLoading = true, serversError = null) }
        scope.launch {
            when (val r = backend.servers(id, number, mode, title, source)) {
                is Reply.Ok -> _state.update {
                    if (it.selectedSource != source) it else it.copy(servers = r.value, serversLoading = false)
                }
                is Reply.Err -> _state.update {
                    if (it.selectedSource != source) it else it.copy(serversError = r.message, serversLoading = false)
                }
            }
        }
    }

    fun selectSource(sourceId: String, label: String) = _state.update {
        it.copy(
            selectedSource = sourceId, selectedSourceLabel = label,
            selectedServer = AUTO, selectedServerLabel = AUTO,
            servers = null, serversError = null, serversLoading = false,
        )
    }

    fun selectServer(candidateId: String, label: String) =
        _state.update { it.copy(selectedServer = candidateId, selectedServerLabel = label) }

    fun watchLater() = act { backend.libraryStatus(id, "watch_later") }

    fun toggleFavorite() = act { entry -> backend.libraryFavorite(id, !entry.favorite) }

    /** Make sure the show is in the library (so it has title/mode/total), then run [block] on it. */
    private fun act(block: suspend (LibraryEntry) -> Reply<LibraryEntry>) {
        scope.launch { actions.withLock {
            var entry = _state.value.entry
            if (entry == null) {
                when (val up = backend.libraryUpsert(id, title, mode, libraryTotal(numbers))) {
                    is Reply.Ok -> entry = up.value
                    is Reply.Err -> { _state.update { it.copy(actionError = up.message) }; return@withLock }
                }
            }
            when (val r = block(entry)) {
                is Reply.Ok -> _state.update { it.copy(entry = r.value, episodes = cells(numbers, r.value), actionError = null) }
                is Reply.Err -> _state.update { it.copy(entry = entry, actionError = r.message) }
            }
        } }
    }

    override fun onCleared() { scope.cancel() }
}
