package com.animux.app.data.downloads

import com.animux.app.data.Mode
import org.json.JSONException
import org.json.JSONObject

/**
 * What offline playback needs besides the media bytes; stored as `DownloadRequest.data`. Paths here are
 * built by the app (hashes), never from titles.
 */
data class DownloadMeta(
    val seriesId: String,
    val seriesTitle: String,
    val mode: Mode,
    val episode: String,
    val subtitlePath: String,
    val subtitleMime: String,
    val subtitleLang: String,
    val audioLang: String,
    val referer: String,
    val origin: String,
    val subtitlesByDefault: Boolean,
) {
    val key: DownloadKey get() = DownloadKey(seriesId, mode, episode)

    fun toJson(): ByteArray = JSONObject()
        .put("seriesId", seriesId).put("seriesTitle", seriesTitle).put("mode", mode.name).put("episode", episode)
        .put("subtitlePath", subtitlePath).put("subtitleMime", subtitleMime).put("subtitleLang", subtitleLang)
        .put("audioLang", audioLang).put("referer", referer).put("origin", origin)
        .put("subtitlesByDefault", subtitlesByDefault)
        .toString().toByteArray(Charsets.UTF_8)

    companion object {
        fun fromJson(bytes: ByteArray): DownloadMeta? = try {
            val o = JSONObject(String(bytes, Charsets.UTF_8))
            val mode = Mode.entries.firstOrNull { it.name == o.getString("mode") }
            val seriesId = o.getString("seriesId")
            val episode = o.getString("episode")
            if (mode == null || seriesId.isEmpty() || episode.isEmpty()) null else DownloadMeta(
                seriesId = seriesId, seriesTitle = o.optString("seriesTitle"), mode = mode, episode = episode,
                subtitlePath = o.optString("subtitlePath"), subtitleMime = o.optString("subtitleMime"),
                subtitleLang = o.optString("subtitleLang"), audioLang = o.optString("audioLang"),
                referer = o.optString("referer"), origin = o.optString("origin"),
                subtitlesByDefault = o.optBoolean("subtitlesByDefault", true),
            )
        } catch (_: JSONException) {
            null
        }
    }
}
