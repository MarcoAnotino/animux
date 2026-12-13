package com.animux.app.ui.home

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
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
    val history: List<HistoryRow> = emptyList(),
    val loading: Boolean = true,
    val error: String? = null,
)

class HomeViewModel(
    private val backend: AnimuxBackend,
    private val settings: Settings,
    dispatcher: CoroutineDispatcher,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(HomeState(mode = settings.mode.value))
    val state: StateFlow<HomeState> = _state
    private var job: Job? = null

    init {
        scope.launch { settings.mode.collect { m -> _state.update { it.copy(mode = m) } } }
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
                it.copy(continueEntry = resumable, continuePoint = point, history = rows, loading = false, error = null)
            }
        }
    }

    override fun onCleared() {
        scope.cancel()
    }
}
