package com.animux.app.data

data class SearchItem(val id: String, val title: String, val totalEpisodes: Int, val extractor: String)

data class Stream(
    val url: String,
    val referer: String,
    val origin: String,
    val extractor: String,
    val audioLang: String,
    val subtitleUrl: String,
    val ext: String,
    val cdnBytesPerSecond: Double,
    val cdnRatio: Double,
    val source: String,
    val serverLabel: String,
)

data class Resume(val episode: String, val positionS: Double, val durationS: Double)

data class LibraryEntry(
    val id: String,
    val title: String,
    val status: String,
    val language: String,
    val mode: String,
    val watchedEpisodes: List<String>,
    val lastEpisode: String?,
    val totalEpisodes: Int?,
    val favorite: Boolean,
    val resume: Resume?,
    val progress: Map<String, Double>,
)

data class HistoryItem(
    val id: String,
    val title: String,
    val episode: String,
    val mode: String,
    val language: String,
)

data class SourceOption(val sourceId: String, val label: String, val status: String, val detail: String)

data class ServerOption(val candidateId: String, val label: String, val quality: String, val status: String)

data class Details(val coverUrl: String, val synopsis: String, val totalEpisodes: Int)

data class SubtitleFile(val path: String, val mime: String)

data class ProgressResult(val entry: LibraryEntry, val watched: Boolean)

/** What a library backup import wrote: series in the library and shows in the history. */
data class BackupCounts(val library: Int, val history: Int)

sealed interface Reply<out T> {
    data class Ok<out T>(val value: T) : Reply<T>
    data class Err(val message: String) : Reply<Nothing>
}

enum class Mode(val lang: String, val dub: Boolean, val label: String) {
    SUB_ES("es", false, "sub es"),
    SUB_EN("en", false, "sub en"),
    DUB_ES("es", true, "dub es"),
    DUB_EN("en", true, "dub en");

    /** Value stored in the library's `mode` field ("sub" or "dub"). */
    val libraryMode: String get() = if (dub) "dub" else "sub"

    companion object {
        fun of(lang: String, mode: String): Mode =
            entries.firstOrNull { it.lang == lang && it.libraryMode == mode } ?: SUB_ES

        fun fromName(name: String?): Mode = entries.firstOrNull { it.name == name } ?: SUB_ES
    }
}

/** One row of "últimos episodios": a source series id (plays with source/server auto) and its new episode. */
data class LatestEpisode(val id: String, val title: String, val episode: String, val image: String, val fresh: Boolean)

/** An AniList title: [note] is "ep 10 · jue" (en emisión) or "en emisión"/"terminado" (tendencias). */
data class FeedTitle(val title: String, val image: String, val note: String)

data class UpcomingTitle(val title: String, val image: String, val day: String, val month: String)

data class HomeFeed(
    val latest: List<LatestEpisode>,
    val airing: List<FeedTitle>,
    val trending: List<FeedTitle>,
    val upcoming: List<UpcomingTitle>,
    /** Saved lists past their 30 minutes, shown at once while fresh ones are fetched. */
    val stale: Boolean = false,
) {
    companion object {
        val EMPTY = HomeFeed(emptyList(), emptyList(), emptyList(), emptyList())
    }
}
