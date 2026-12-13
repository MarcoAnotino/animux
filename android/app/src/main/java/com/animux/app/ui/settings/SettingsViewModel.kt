package com.animux.app.ui.settings

import androidx.lifecycle.ViewModel
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Reply
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** [status] is the one-line result under the backup rows; [pendingImport] waits for "sí / no". */
data class SettingsUiState(val status: String = "", val pendingImport: String? = null, val busy: Boolean = false)

/** Library backup from Ajustes. The file picker moves bytes; Python validates and writes them. */
class SettingsViewModel(private val backend: AnimuxBackend, dispatcher: CoroutineDispatcher) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(SettingsUiState())
    val state: StateFlow<SettingsUiState> = _state

    /** [write] puts the text into the document the user chose; it may throw an IOException. */
    fun export(write: (String) -> Unit) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, status = "exportando…") }
        scope.launch {
            val status = when (val r = backend.backupExport()) {
                is Reply.Ok -> runCatching { write(r.value) }.fold(
                    onSuccess = { "biblioteca exportada" },
                    onFailure = { "no se pudo exportar: ${it.message.orEmpty()}" },
                )
                is Reply.Err -> "no se pudo exportar: ${r.message}"
            }
            _state.update { it.copy(busy = false, status = status) }
        }
    }

    /** The picked file's text; over [MAX_BACKUP_BYTES] it is refused here, before Python sees it. */
    fun pickImport(text: String) {
        if (text.toByteArray(Charsets.UTF_8).size > MAX_BACKUP_BYTES) {
            _state.update { it.copy(pendingImport = null, status = "archivo demasiado grande") }
            return
        }
        _state.update { it.copy(pendingImport = text, status = "") }
    }

    fun cancelImport() = _state.update { it.copy(pendingImport = null, status = "") }

    fun confirmImport() {
        val text = _state.value.pendingImport ?: return
        if (_state.value.busy) return
        _state.update { it.copy(pendingImport = null, busy = true, status = "importando…") }
        scope.launch {
            val status = when (val r = backend.backupImport(text)) {
                is Reply.Ok -> "importado: ${r.value.library} series · ${r.value.history} en historial"
                is Reply.Err -> "no se pudo importar: ${r.message}"
            }
            _state.update { it.copy(busy = false, status = status) }
        }
    }

    override fun onCleared() = scope.cancel()

    companion object {
        /** Same cap as `mobile_api._BACKUP_MAX_BYTES`. */
        const val MAX_BACKUP_BYTES = 5 * 1024 * 1024
    }
}
