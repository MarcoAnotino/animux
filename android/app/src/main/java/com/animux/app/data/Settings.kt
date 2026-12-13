package com.animux.app.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Small preferences surface: default mode and recent searches. Behind an interface so ViewModel tests can fake it. */
interface Settings {
    val mode: StateFlow<Mode>
    /** Newest first, at most [MAX_RECENTS], unique ignoring case. */
    val recents: StateFlow<List<String>>
    fun setMode(mode: Mode)
    fun addRecent(query: String)
    /** Downloads may use mobile data (default: Wi-Fi only). */
    val mobileData: StateFlow<Boolean>
    /** Downloads cap at 1080p instead of 720p. */
    val hdDownloads: StateFlow<Boolean>
    fun setMobileData(on: Boolean)
    fun setHdDownloads(on: Boolean)

    companion object {
        const val MAX_RECENTS = 8

        fun pushRecent(current: List<String>, query: String): List<String> {
            val q = query.trim()
            if (q.isEmpty()) return current
            return (listOf(q) + current.filterNot { it.equals(q, ignoreCase = true) }).take(MAX_RECENTS)
        }
    }
}

class SharedPrefsSettings(context: Context) : Settings {
    private val prefs = context.applicationContext.getSharedPreferences("animux", Context.MODE_PRIVATE)
    private val _mode = MutableStateFlow(Mode.fromName(prefs.getString(KEY_MODE, null)))
    private val _recents = MutableStateFlow(readRecents())

    override val mode: StateFlow<Mode> = _mode
    override val recents: StateFlow<List<String>> = _recents

    override fun setMode(mode: Mode) {
        prefs.edit().putString(KEY_MODE, mode.name).apply()
        _mode.value = mode
    }

    override fun addRecent(query: String) {
        val next = Settings.pushRecent(_recents.value, query)
        if (next == _recents.value) return
        // Newline-separated: a search can contain any character except a line break.
        prefs.edit().putString(KEY_RECENTS, next.joinToString("\n")).apply()
        _recents.value = next
    }

    private val _mobileData = MutableStateFlow(prefs.getBoolean(KEY_MOBILE_DATA, false))
    private val _hd = MutableStateFlow(prefs.getBoolean(KEY_HD, false))
    override val mobileData: StateFlow<Boolean> = _mobileData
    override val hdDownloads: StateFlow<Boolean> = _hd

    override fun setMobileData(on: Boolean) {
        prefs.edit().putBoolean(KEY_MOBILE_DATA, on).apply()
        _mobileData.value = on
    }

    override fun setHdDownloads(on: Boolean) {
        prefs.edit().putBoolean(KEY_HD, on).apply()
        _hd.value = on
    }

    private fun readRecents() =
        prefs.getString(KEY_RECENTS, "").orEmpty().split("\n").filter { it.isNotBlank() }.take(Settings.MAX_RECENTS)

    private companion object {
        const val KEY_MODE = "mode"
        const val KEY_RECENTS = "recents"
        const val KEY_MOBILE_DATA = "downloads_mobile_data"
        const val KEY_HD = "downloads_hd"
    }
}
