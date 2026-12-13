package com.animux.app

import com.animux.app.data.Mode
import com.animux.app.data.Settings
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

class FakeSettings(mode: Mode = Mode.SUB_ES, recents: List<String> = emptyList()) : Settings {
    private val _mode = MutableStateFlow(mode)
    private val _recents = MutableStateFlow(recents)
    override val mode: StateFlow<Mode> = _mode
    override val recents: StateFlow<List<String>> = _recents
    override fun setMode(mode: Mode) { _mode.value = mode }
    override fun addRecent(query: String) { _recents.value = Settings.pushRecent(_recents.value, query) }
    override val mobileData = MutableStateFlow(false)
    override val hdDownloads = MutableStateFlow(false)
    override fun setMobileData(on: Boolean) { mobileData.value = on }
    override fun setHdDownloads(on: Boolean) { hdDownloads.value = on }
}
