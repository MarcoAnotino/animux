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

    /**
     * The home lists come from third-party pages: Python validated them and this checks again,
     * so a compromised facade or cache cannot hand the UI a foreign id, a non-https image or markup.
     */
    fun homeFeed(raw: String): Reply<HomeFeed> = decode(raw) { root ->
        HomeFeed(
            latest = root.lenientObjects("latest").mapNotNull { o ->
                val id = o.str("id")
                val title = feedTitle(o)
                val episode = o.str("episode")
                if (title.isEmpty() || !LATEST_ID.matches(id) || !EPISODE.matches(episode)) null
                else LatestEpisode(id, title, episode, feedImage(o), o.optBoolean("fresh", false))
            }.distinctBy { it.id to it.episode },
            airing = root.lenientObjects("airing").mapNotNull { o ->
                val episode = o.str("next_episode")
                val day = o.str("next_weekday")
                val note = when {
                    !EPISODE.matches(episode) -> ""
                    day in WEEKDAYS -> "ep $episode · $day"
                    else -> "ep $episode"
                }
                feedTitle(o).takeIf { it.isNotEmpty() }?.let { FeedTitle(it, feedImage(o), note) }
            }.distinctBy { it.title },
            trending = root.lenientObjects("trending").mapNotNull { o ->
                val status = o.str("status").takeIf { it in TRENDING_STATUS }.orEmpty()
                feedTitle(o).takeIf { it.isNotEmpty() }?.let { FeedTitle(it, feedImage(o), status) }
            }.distinctBy { it.title },
            upcoming = root.lenientObjects("upcoming").mapNotNull { o ->
                val day = o.str("day").toIntOrNull()
                val month = o.str("month")
                val title = feedTitle(o)
                if (title.isEmpty() || day == null || day !in 1..31 || month !in MONTHS) null
                else UpcomingTitle(title, feedImage(o), "%02d".format(day), month)
            }.distinctBy { it.title },
            stale = root.optBoolean("stale", false),
        )
    }

    private const val FEED_MAX = 12
    private const val FEED_TITLE_MAX = 120
    private val LATEST_ID = Regex("""(animeav1:https://animeav1\.com/media/[a-z0-9-]{1,120}|jkanime:https://jkanime\.net/[a-z0-9-]{1,120}/)""")
    private val EPISODE = Regex("""\d{1,5}""")
    private val WEEKDAYS = setOf("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
    private val MONTHS = setOf("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
    private val TRENDING_STATUS = setOf("en emisión", "terminado")
    private val TAG = Regex("<[^>]*>")
    private val MARKUP = Regex("[<>]")
    private val SPACES = Regex("""\s+""")

    /** Tags become spaces, stray angle brackets go, whitespace collapses: plain text like Python's clean_title. */
    private fun feedTitle(o: JSONObject): String =
        o.str("title").replace(TAG, " ").replace(MARKUP, "").replace(SPACES, " ").trim().take(FEED_TITLE_MAX)

    /** Same cover hosts as Python's `home_feed.COVER_HOSTS`: no tracker or LAN address reaches Coil. */
    private val COVER_HOSTS = setOf("s4.anilist.co", "cdn.animeav1.com", "cdn.jkdesa.com")

    private fun feedImage(o: JSONObject): String {
        val url = o.str("image")
        if (!isHttpsUrl(url)) return ""
        val host = runCatching { java.net.URI(url).host }.getOrNull()?.lowercase()
        return if (host in COVER_HOSTS) url else ""
    }

    /** Like [objects], but a non-object entry or a non-array value is skipped instead of failing the reply. */
    private fun JSONObject.lenientObjects(key: String): List<JSONObject> {
        val array = optJSONArray(key) ?: return emptyList()
        return (0 until array.length()).mapNotNull { array.optJSONObject(it) }.take(FEED_MAX)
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
