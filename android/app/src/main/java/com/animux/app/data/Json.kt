package com.animux.app.data

import org.json.JSONArray
import org.json.JSONObject

/** Pure decoders for the replies of `mobile_api.py`. Never throw: malformed input becomes Reply.Err. */
object Json {
    fun search(raw: String): Reply<List<SearchItem>> = decode(raw) { root ->
        root.objects("items").map {
            SearchItem(it.str("id"), it.str("title"), it.intOr("total_episodes", 0), it.str("extractor"))
        }
    }

    fun episodes(raw: String): Reply<List<String>> = decode(raw) { root ->
        val array = root.optJSONArray("episodes") ?: JSONArray()
        List(array.length()) { array.get(it).toString() }
    }

    fun episode(raw: String): Reply<Stream> = decode(raw) { root ->
        val r = root.getJSONObject("result")
        Stream(
            url = r.str("url"), referer = r.str("referer"), origin = r.str("origin"),
            extractor = r.str("extractor"), audioLang = r.str("audio_lang"),
            subtitleUrl = r.str("subtitle_url"), ext = r.str("ext"),
            cdnBytesPerSecond = r.dbl("cdn_bytes_per_second"), cdnRatio = r.dbl("cdn_ratio"),
            source = r.str("source"), serverLabel = r.str("server_label"),
        )
    }

    fun sources(raw: String): Reply<List<SourceOption>> = decode(raw) { root ->
        root.objects("sources").map {
            SourceOption(it.str("source_id"), it.str("label"), it.str("status"), it.str("detail"))
        }
    }

    fun servers(raw: String): Reply<List<ServerOption>> = decode(raw) { root ->
        root.objects("servers").map {
            ServerOption(it.str("candidate_id"), it.str("label"), it.str("quality"), it.str("status"))
        }
    }

    fun details(raw: String): Reply<Details> = decode(raw) { root ->
        Details(root.str("cover_url").takeIf(::isHttpsUrl).orEmpty(), root.str("synopsis"), root.intOr("total_episodes", 0))
    }

    fun subtitle(raw: String): Reply<SubtitleFile> = decode(raw) { root ->
        SubtitleFile(root.str("path"), root.str("mime"))
    }

    fun url(raw: String): Reply<String> = decode(raw) { it.str("url") }

    fun unit(raw: String): Reply<Unit> = decode(raw) { }

    fun backupText(raw: String): Reply<String> = decode(raw) { it.str("text") }

    fun backupCounts(raw: String): Reply<BackupCounts> = decode(raw) { root ->
        BackupCounts(root.intOr("library", 0), root.intOr("history", 0))
    }

    fun library(raw: String): Reply<List<LibraryEntry>> = decode(raw) { root ->
        root.objects("entries").map(::entry)
    }

    fun entry(raw: String): Reply<LibraryEntry> = decode(raw) { entry(it.getJSONObject("entry")) }

    fun progress(raw: String): Reply<ProgressResult> = decode(raw) { root ->
        ProgressResult(entry(root.getJSONObject("entry")), root.optBoolean("watched", false))
    }

    fun history(raw: String): Reply<List<HistoryItem>> = decode(raw) { root ->
        root.objects("items").map {
            HistoryItem(it.str("id"), it.str("title"), it.str("episode"), it.str("mode"), it.str("language"))
        }
    }

    private fun entry(o: JSONObject): LibraryEntry {
        val watched = o.optJSONArray("watched_episodes") ?: JSONArray()
        val marks = o.optJSONObject("progress")
        val resume = o.optJSONObject("resume")?.let {
            Resume(it.str("episode"), it.dbl("position_s"), it.dbl("duration_s"))
        }
        return LibraryEntry(
            id = o.str("id"), title = o.str("title"), status = o.str("status"),
            language = o.str("language"), mode = o.str("mode"),
            watchedEpisodes = List(watched.length()) { watched.get(it).toString() },
            lastEpisode = o.nullableStr("last_episode"),
            totalEpisodes = if (o.isNull("total_episodes") || !o.has("total_episodes")) null else o.intOr("total_episodes", 0),
            favorite = o.optBoolean("favorite", false),
            resume = resume,
            progress = marks?.keys()?.asSequence()?.associateWith { marks.dbl(it) } ?: emptyMap(),
        )
    }

    private fun <T> decode(raw: String, block: (JSONObject) -> T): Reply<T> = try {
        val root = JSONObject(raw)
        if (root.optBoolean("ok", false)) Reply.Ok(block(root))
        else Reply.Err(root.optString("error", "").ifEmpty { "error desconocido" })
    } catch (e: Exception) {
        Reply.Err("respuesta inválida: ${e.message}")
    }

    private fun JSONObject.str(key: String): String =
        if (isNull(key)) "" else opt(key)?.toString().orEmpty()

    private fun JSONObject.nullableStr(key: String): String? =
        if (isNull(key)) null else opt(key)?.toString()?.ifEmpty { null }

    private fun JSONObject.dbl(key: String): Double =
        if (isNull(key)) 0.0 else optDouble(key, 0.0).let { if (it.isNaN()) 0.0 else it }

    /** The facade sends "" for a missing count; treat anything non-numeric as the default. */
    private fun JSONObject.intOr(key: String, default: Int): Int {
        val value = opt(key)
        return when (value) {
            is Number -> value.toInt()
            is String -> value.toDoubleOrNull()?.toInt() ?: default
            else -> default
        }
    }

    private fun JSONObject.objects(key: String): List<JSONObject> {
        val array = optJSONArray(key) ?: return emptyList()
        return List(array.length()) { array.getJSONObject(it) }
    }
}
