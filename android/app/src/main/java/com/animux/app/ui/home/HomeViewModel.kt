package com.animux.app.ui.home

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.HomeFeed
import com.animux.app.data.LibraryEntry
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Settings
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

data class HistoryRow(val id: String, val title: String, val mode: Mode, val watched: Int, val total: Int?) {
    val complete: Boolean get() = total != null && total > 0 && watched >= total
}

data class HomeState(
    val mode: Mode = Mode.SUB_ES,
    val continueEntry: LibraryEntry? = null,
    /** What the card shows for [continueEntry]: the episode (null = not knowable) and, if unfinished, its time. */
    val continuePoint: ContinuePoint? = null,
    /** The newest [HISTORY_ROWS] entries; the rest live in Biblioteca. */
    val history: List<HistoryRow> = emptyList(),
    val hasMoreHistory: Boolean = false,
    /** Cover of [continueEntry] from AniList, null while unknown or unavailable. */
    val continueCover: String? = null,
    /** Online lists for [mode]; empty while loading, offline or failed (each section then hides). */
    val feed: HomeFeed = HomeFeed.EMPTY,
    val loading: Boolean = true,
    val error: String? = null,
    /** The lists answered once (with data, empty or failed). */
    val feedSettled: Boolean = false,
) {
    /** Local sections and lists are in: the splash can make way for Inicio. */
    val ready: Boolean get() = !loading && feedSettled
}

class HomeViewModel(
    private val backend: AnimuxBackend,
    private val settings: Settings,
    dispatcher: CoroutineDispatcher,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(HomeState(mode = settings.mode.value))
    val state: StateFlow<HomeState> = _state
    private var job: Job? = null
    private var feedJob: Job? = null
    private var coverJob: Job? = null
    private var coverTitle: String? = null

    init {
        scope.launch {
            settings.mode.collect { m ->
                if (m == _state.value.mode) return@collect
                _state.update { it.copy(mode = m, feed = HomeFeed.EMPTY) }
                loadFeed(m)
            }
        }
        refresh()
    }

    fun setMode(mode: Mode) = settings.setMode(mode)

    fun refresh() {
        job?.cancel()
        job = scope.launch {
            _state.update { it.copy(loading = true, error = null) }
            val history = backend.history(20)
            val library = backend.library("all")
            val err = (history as? Reply.Err)?.message ?: (library as? Reply.Err)?.message
            if (err != null) {
                _state.update { it.copy(loading = false, error = err) }
                loadFeed(_state.value.mode)
                return@launch
            }
            val items = (history as Reply.Ok).value
            val entries = (library as Reply.Ok).value.associateBy { it.id }
            // history() is ordered newest first, so the first resumable entry has the newest resume.
            val resumable = items.firstNotNullOfOrNull { h -> entries[h.id]?.takeIf { it.resume != null } }
            val rows = items.map { h ->
                val e = entries[h.id]
                HistoryRow(
                    h.id, h.title.ifEmpty { e?.title.orEmpty() }, Mode.of(h.language, h.mode),
                    watched = e?.watchedEpisodes?.size ?: 0, total = e?.totalEpisodes,
                )
            }
            val point = resumable?.let { continuePoint(it, null) }
            _state.update {
                it.copy(
                    continueEntry = resumable, continuePoint = point,
                    history = rows.take(HISTORY_ROWS), hasMoreHistory = rows.size > HISTORY_ROWS,
                    loading = false, error = null,
                )
            }
            // The online parts go after the local ones so "continuar" never waits on the network.
            // Lists before cover: they share one Python lane, and the lists usually come from the
            // phone's cache while the cover always asks AniList.
            loadFeed(_state.value.mode)
            loadCover(resumable?.title)
        }
    }

    private fun loadFeed(mode: Mode) {
        feedJob?.cancel()
        feedJob = scope.launch {
            // Saved lists first (even past 30 min), so Inicio is full when the splash goes; then,
            // if they were old, the fresh ones. A failure keeps what is shown: Python already
            // answers offline with cached or empty lists.
            val saved = backend.homeFeed(mode, allowStale = true)
            if (settings.mode.value != mode) return@launch
            _state.update { s -> if (saved is Reply.Ok) s.copy(feed = saved.value, feedSettled = true) else s.copy(feedSettled = true) }
            if (saved !is Reply.Ok || !saved.value.stale) return@launch
            val fresh = backend.homeFeed(mode, allowStale = false)
            if (fresh is Reply.Ok && settings.mode.value == mode) _state.update { it.copy(feed = fresh.value) }
        }
    }

    private fun loadCover(title: String?) {
        if (title == null) {
            coverJob?.cancel(); coverTitle = null
            _state.update { it.copy(continueCover = null) }
            return
        }
        if (title == coverTitle) return
        coverJob?.cancel()
        coverTitle = title
        _state.update { it.copy(continueCover = null) }
        coverJob = scope.launch {
            val reply = backend.details(title)
            // Only a failed request is retried on the next visit; "no cover" is an answer.
            if (reply is Reply.Err) coverTitle = null
            val cover = (reply as? Reply.Ok)?.value?.coverUrl?.ifEmpty { null }
            _state.update { it.copy(continueCover = cover) }
        }
    }

    override fun onCleared() {
        scope.cancel()
    }
}

private const val HISTORY_ROWS = 3
