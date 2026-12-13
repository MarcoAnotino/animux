package com.animux.app

import android.app.Application
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.PythonBridge
import com.animux.app.data.Settings
import com.animux.app.data.SharedPrefsSettings
import com.animux.app.data.downloads.DownloadsRuntime

/**
 * Process-wide services. The activity is recreated on config changes it does not handle (dark mode,
 * font size, locale) while back-stack ViewModels survive, so these must outlive it: one PythonBridge
 * keeps every mobile_api call on one lane, one Settings keeps one mode flow for every screen.
 */
class AnimuxApplication : Application() {
    val backend: AnimuxBackend by lazy { PythonBridge(this) }
    val settings: Settings by lazy { SharedPrefsSettings(this) }
    /** Created on first use from the main thread (UI or the downloads service). */
    val downloads: DownloadsRuntime by lazy {
        DownloadsRuntime(
            this, backend,
            allowMobileData = { settings.mobileData.value },
            hd = { settings.hdDownloads.value },
        )
    }
}
