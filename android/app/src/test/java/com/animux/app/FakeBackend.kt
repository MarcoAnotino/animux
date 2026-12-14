package com.animux.app

import com.animux.app.data.*

/** Test double for [AnimuxBackend]: every call is overridable, unused ones fail loudly as Reply.Err. */
open class FakeBackend : AnimuxBackend {
    var searchReply: (String, Mode) -> Reply<List<SearchItem>> = { _, _ -> Reply.Ok(emptyList()) }
    var detailsReply: (String) -> Reply<Details> = { Reply.Err("sin detalles") }
    var libraryReply: () -> Reply<List<LibraryEntry>> = { Reply.Ok(emptyList()) }
    var historyReply: () -> Reply<List<HistoryItem>> = { Reply.Ok(emptyList()) }
    var episodesReply: (String, Mode, String) -> Reply<List<String>> = { _, _, _ -> Reply.Ok(emptyList()) }
    var sourcesReply: (String) -> Reply<List<SourceOption>> = { Reply.Ok(emptyList()) }
    var serversReply: (String, String) -> Reply<List<ServerOption>> = { _, _ -> Reply.Ok(emptyList()) }
    var upsertReply: (String, String, Mode, String?) -> Reply<LibraryEntry> = { id, title, _, total -> Reply.Ok(entry(id, title, total = total?.toDoubleOrNull()?.toInt())) }
    var statusReply: (String, String) -> Reply<LibraryEntry> = { id, status -> Reply.Ok(entry(id).copy(status = status)) }
    var favoriteReply: (String, Boolean) -> Reply<LibraryEntry> = { id, fav -> Reply.Ok(entry(id).copy(favorite = fav)) }
    var removeReply: (String) -> Reply<Unit> = { Reply.Ok(Unit) }
    var episodeReply: (String, String, Mode) -> Reply<Stream> = { _, _, _ -> Reply.Err("unused") }
    var subtitleFileReply: (String) -> Reply<SubtitleFile> = { Reply.Err("unused") }
    var backupExportReply: () -> Reply<String> = { Reply.Err("unused") }
    var backupImportReply: (String) -> Reply<BackupCounts> = { Reply.Err("unused") }
    val calls = mutableListOf<String>()
    var actionDelayMs = 0L
    var searchDelayMs = 0L
    var detailsDelayMs = 0L
    val searchCalls = mutableListOf<Pair<String, Mode>>()
    var homeFeedReply: (Mode) -> Reply<HomeFeed> = { Reply.Ok(HomeFeed.EMPTY) }
    var homeFeedDelayMs = 0L
    val homeFeedCalls = mutableListOf<Mode>()
    /** Answer when the saved lists may be old (Inicio asks this first); null = same as [homeFeedReply]. */
    var homeFeedStaleReply: ((Mode) -> Reply<HomeFeed>)? = null
    val homeFeedAllowStale = mutableListOf<Boolean>()

    private fun <T> unused(): Reply<T> = Reply.Err("unused")

    override suspend fun search(query: String, mode: Mode): Reply<List<SearchItem>> {
        searchCalls += query to mode
        if (searchDelayMs > 0) kotlinx.coroutines.delay(searchDelayMs)
        return searchReply(query, mode)
    }
    override suspend fun episodes(id: String, mode: Mode, title: String): Reply<List<String>> = episodesReply(id, mode, title)
    override suspend fun episode(id: String, number: String, mode: Mode, title: String, source: String, server: String): Reply<Stream> { calls += "episode:$number"; return episodeReply(id, number, mode) }
    override suspend fun sources(id: String, number: String, mode: Mode, title: String): Reply<List<SourceOption>> { calls += "sources:$number"; return sourcesReply(number) }
    override suspend fun servers(id: String, number: String, mode: Mode, title: String, source: String): Reply<List<ServerOption>> { calls += "servers:$number:$source"; return serversReply(number, source) }
    val detailsCalls = mutableListOf<String>()
    /** Order of the online calls Inicio makes: "details" and "homeFeed". */
    val onlineCalls = mutableListOf<String>()
    override suspend fun details(title: String): Reply<Details> {
        detailsCalls += title
        onlineCalls += "details"
        if (detailsDelayMs > 0) kotlinx.coroutines.delay(detailsDelayMs)
        return detailsReply(title)
    }
    override suspend fun subtitle(url: String, referer: String, origin: String): Reply<SubtitleFile> { calls += "subtitle"; return subtitleFileReply(url) }
    override suspend fun proxyStart(url: String, referer: String, origin: String): Reply<String> = unused()
    override suspend fun proxyStop(): Reply<Unit> = unused()
    override suspend fun library(view: String) = libraryReply()
    override suspend fun libraryUpsert(id: String, title: String, mode: Mode, total: String?): Reply<LibraryEntry> { calls += "upsert:$id:$total"; if (actionDelayMs > 0) kotlinx.coroutines.delay(actionDelayMs); return upsertReply(id, title, mode, total) }
    override suspend fun libraryStatus(id: String, status: String): Reply<LibraryEntry> { calls += "status:$status"; return statusReply(id, status) }
    override suspend fun libraryFavorite(id: String, favorite: Boolean): Reply<LibraryEntry> { calls += "favorite:$favorite"; if (actionDelayMs > 0) kotlinx.coroutines.delay(actionDelayMs); return favoriteReply(id, favorite) }
    override suspend fun libraryRemove(id: String): Reply<Unit> { calls += "remove:$id"; return removeReply(id) }
    override suspend fun progress(id: String, title: String, mode: Mode, episode: String, positionS: Double, durationS: Double, total: String?): Reply<ProgressResult> = unused()
    override suspend fun history(limit: Int) = historyReply()
    override suspend fun backupExport(): Reply<String> { calls += "backupExport"; return backupExportReply() }
    override suspend fun backupImport(text: String): Reply<BackupCounts> { calls += "backupImport:$text"; return backupImportReply(text) }
    override suspend fun homeFeed(mode: Mode, allowStale: Boolean): Reply<HomeFeed> {
        homeFeedCalls += mode
        homeFeedAllowStale += allowStale
        onlineCalls += "homeFeed"
        if (homeFeedDelayMs > 0) kotlinx.coroutines.delay(homeFeedDelayMs)
        return (if (allowStale) homeFeedStaleReply ?: homeFeedReply else homeFeedReply)(mode)
    }
}

fun entry(
    id: String, title: String = id, resume: Resume? = null, last: String? = null,
    watched: List<String> = emptyList(), total: Int? = 12,
) = LibraryEntry(
    id = id, title = title, status = "watching", language = "es", mode = "sub",
    watchedEpisodes = watched, lastEpisode = last, totalEpisodes = total, favorite = false,
    resume = resume, progress = emptyMap(),
)

fun historyItem(id: String, title: String = id, episode: String = "1") =
    HistoryItem(id, title, episode, "sub", "es")
