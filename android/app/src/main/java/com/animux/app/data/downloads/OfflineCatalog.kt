package com.animux.app.data.downloads

import com.animux.app.data.Mode

/** Finished downloads as the player sees them. [DownloadsRuntime] in production. */
interface OfflineCatalog {
    /** Metadata of a finished download, or null when that episode is not downloaded. */
    fun meta(id: String): DownloadMeta?

    /** Downloaded episode numbers of a series in one mode (any order). */
    fun episodes(seriesId: String, mode: Mode): List<String>

    companion object {
        val NONE = object : OfflineCatalog {
            override fun meta(id: String): DownloadMeta? = null
            override fun episodes(seriesId: String, mode: Mode): List<String> = emptyList()
        }
    }
}
