package com.animux.app.data.downloads

import com.animux.app.data.Mode

/**
 * One downloaded episode: series, mode and episode number. Its [id] is the Media3 download id and the
 * queue key, `"<seriesId>|<MODE_NAME>|<episode>"`. Series ids may contain `|`, so [parse] splits on the
 * last two separators.
 */
data class DownloadKey(val seriesId: String, val mode: Mode, val episode: String) {
    val id: String get() = "$seriesId|${mode.name}|$episode"

    companion object {
        fun parse(id: String): DownloadKey? {
            val last = id.lastIndexOf('|')
            if (last <= 0) return null
            val middle = id.lastIndexOf('|', last - 1)
            if (middle <= 0) return null
            val series = id.substring(0, middle)
            val modeName = id.substring(middle + 1, last)
            val episode = id.substring(last + 1)
            val mode = Mode.entries.firstOrNull { it.name == modeName } ?: return null
            if (series.isEmpty() || episode.isEmpty()) return null
            return DownloadKey(series, mode, episode)
        }
    }
}
