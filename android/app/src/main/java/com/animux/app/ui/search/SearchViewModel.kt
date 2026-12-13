package com.animux.app.ui.search

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Details
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.SearchItem
import com.animux.app.data.Settings
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

const val DEBOUNCE_MS = 350L

enum class PreviewStatus { LOADING, LOADED, FAILED }

data class SearchState(
    val query: String = "",
    val mode: Mode = Mode.SUB_ES,
    val results: List<SearchItem> = emptyList(),
    val selected: Int = 0,
    val details: Details? = null,
    val status: String = "",
    val error: String? = null,
    val watchedUpTo: String? = null,
    val recents: List<String> = emptyList(),
    /** True from the keystroke (debounce window included) until the search reply arrives. */
    val searching: Boolean = false,
    /** True once a search for the current query has completed (successfully or not). */
    val searched: Boolean = false,
    val preview: PreviewStatus = PreviewStatus.LOADING,
    val previewError: String? = null,
)

class SearchViewModel(
    private val backend: AnimuxBackend,
    private val settings: Settings,
    dispatcher: CoroutineDispatcher,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(
        SearchState(mode = settings.mode.value, status = idle(settings.mode.value), recents = settings.recents.value),
    )
    val state: StateFlow<SearchState> = _state
    private var searchJob: Job? = null
    private var detailsJob: Job? = null

    init {
        scope.launch {
            settings.mode.collect { m ->
                if (m != _state.value.mode) {
                    _state.update { it.copy(mode = m, status = idle(m)) }
                    if (_state.value.query.isNotBlank()) search()
                }
            }
        }
        scope.launch { settings.recents.collect { r -> _state.update { it.copy(recents = r) } } }
    }

    fun onQuery(query: String, immediate: Boolean = false) {
        _state.update { it.copy(query = query, searching = query.isNotBlank(), searched = false) }
        searchJob?.cancel()
        detailsJob?.cancel()
        if (query.isBlank()) {
            _state.update { it.copy(results = emptyList(), selected = 0, details = null, error = null, status = idle(it.mode), watchedUpTo = null, searching = false, previewError = null) }
            return
        }
        if (immediate) search() else searchJob = scope.launch { delay(DEBOUNCE_MS); runSearch() }
    }

    /** Search [title] at once, as if typed (Inicio's airing / trending / upcoming rows). Blank or repeated: nothing. */
    fun presearch(title: String) {
        val query = title.trim()
        if (query.isEmpty() || query == _state.value.query) return
        onQuery(query, immediate = true)
    }

    fun retry() { if (_state.value.query.isNotBlank()) search() }

    fun retryPreview() = loadPreview()

    fun setMode(mode: Mode) = settings.setMode(mode)

    fun select(index: Int) {
        val results = _state.value.results
        if (index !in results.indices) return
        _state.update { it.copy(selected = index) }
        loadPreview()
    }

    /** Remember the current query once the user commits to it (opens a result or submits). */
    fun commitRecent() = settings.addRecent(_state.value.query)

    private fun search() {
        searchJob?.cancel()
        searchJob = scope.launch { runSearch() }
    }

    private suspend fun runSearch() {
        val query = _state.value.query.trim()
        val mode = _state.value.mode
        _state.update { it.copy(status = "$ buscar · ${mode.label} · probando…", error = null, searching = true, searched = false) }
        when (val reply = backend.search(query, mode)) {
            is Reply.Ok -> {
                _state.update {
                    it.copy(results = reply.value, selected = 0, details = null, watchedUpTo = null, status = idle(mode), error = null, searching = false, searched = true)
                }
                loadPreview()
            }
            is Reply.Err -> _state.update {
                it.copy(results = emptyList(), selected = 0, details = null, watchedUpTo = null, status = idle(mode), error = reply.message, searching = false, searched = true, previewError = null)
            }
        }
    }

    private fun loadPreview() {
        detailsJob?.cancel()
        val item = _state.value.results.getOrNull(_state.value.selected) ?: return
        _state.update { it.copy(details = null, watchedUpTo = null, preview = PreviewStatus.LOADING, previewError = null) }
        detailsJob = scope.launch {
            val details = backend.details(item.title)
            val library = backend.library("all")
            val last = (library as? Reply.Ok)?.value?.firstOrNull { it.id == item.id }?.lastEpisode
            _state.update {
                if (it.results.getOrNull(it.selected)?.id != item.id) it
                else when (details) {
                    is Reply.Ok -> it.copy(details = details.value, watchedUpTo = last, preview = PreviewStatus.LOADED, previewError = null)
                    is Reply.Err -> it.copy(details = null, watchedUpTo = last, preview = PreviewStatus.FAILED, previewError = details.message)
                }
            }
        }
    }

    override fun onCleared() {
        scope.cancel()
    }

    private companion object {
        fun idle(mode: Mode) = "$ buscar · ${mode.label}"
    }
}
