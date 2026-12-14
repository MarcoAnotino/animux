package com.animux.app.data

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.withContext

/** One suspend function per facade function of `mobile_api.py`. ViewModels depend on this, tests fake it. */
interface AnimuxBackend {
    suspend fun search(query: String, mode: Mode): Reply<List<SearchItem>>
    suspend fun episodes(id: String, mode: Mode, title: String): Reply<List<String>>
    suspend fun episode(
        id: String, number: String, mode: Mode, title: String,
        source: String = "auto", server: String = "auto",
    ): Reply<Stream>
    suspend fun sources(id: String, number: String, mode: Mode, title: String): Reply<List<SourceOption>>
    suspend fun servers(
        id: String, number: String, mode: Mode, title: String, source: String = "auto",
    ): Reply<List<ServerOption>>
    suspend fun details(title: String): Reply<Details>
    suspend fun subtitle(url: String, referer: String, origin: String): Reply<SubtitleFile>
    suspend fun proxyStart(url: String, referer: String, origin: String): Reply<String>
    suspend fun proxyStop(): Reply<Unit>
    suspend fun library(view: String = "all"): Reply<List<LibraryEntry>>
    suspend fun libraryUpsert(id: String, title: String, mode: Mode, total: String?): Reply<LibraryEntry>
    suspend fun libraryStatus(id: String, status: String): Reply<LibraryEntry>
    suspend fun libraryFavorite(id: String, favorite: Boolean): Reply<LibraryEntry>
    suspend fun libraryRemove(id: String): Reply<Unit>
    suspend fun progress(
        id: String, title: String, mode: Mode, episode: String,
        positionS: Double, durationS: Double, total: String?,
    ): Reply<ProgressResult>
    suspend fun history(limit: Int = 20): Reply<List<HistoryItem>>
    /** The backup document text (library + history), see `mobile_api.backup_export`. */
    suspend fun backupExport(): Reply<String>
    /** Replaces library and history with [text] after Python validates all of it. */
    suspend fun backupImport(text: String): Reply<BackupCounts>
    /** Inicio's online lists for [mode]; never an error for a network failure (empty lists instead). */
    /** [allowStale]: answer from saved lists up to a day old, without the network. */
    suspend fun homeFeed(mode: Mode, allowStale: Boolean = false): Reply<HomeFeed>
}

@OptIn(ExperimentalCoroutinesApi::class)
class PythonBridge(context: Context) : AnimuxBackend {
    private val appContext = context.applicationContext

    // Python is not re-entrant friendly with the facade's shared state; one thread keeps calls ordered.
    private val dispatcher: CoroutineDispatcher = Dispatchers.IO.limitedParallelism(1)

    // Inicio's lists and covers only touch the network and the cache dir, never the facade's shared
    // state (extractor, library, proxy). Their own lane keeps a slow network from holding playback,
    // search and progress saves behind them.
    private val metadataDispatcher: CoroutineDispatcher = Dispatchers.IO.limitedParallelism(1)

    private var api: PyObject? = null

    @Synchronized
    private fun module(): PyObject {
        api?.let { return it }
        if (!Python.isStarted()) Python.start(AndroidPlatform(appContext))
        val module = Python.getInstance().getModule("mobile_api")
        module.callAttr("configure", appContext.filesDir.absolutePath, appContext.cacheDir.absolutePath)
        api = module
        return module
    }

    private suspend fun <T> call(decode: (String) -> Reply<T>, function: String, vararg args: Any?): Reply<T> =
        pythonCall(dispatcher, decode) { module().callAttr(function, *args).toString() }

    override suspend fun search(query: String, mode: Mode) =
        call(Json::search, "search", query, mode.lang, mode.dub)

    override suspend fun episodes(id: String, mode: Mode, title: String) =
        call(Json::episodes, "episodes", id, mode.lang, mode.dub, title)

    override suspend fun episode(
        id: String, number: String, mode: Mode, title: String, source: String, server: String,
    ) = call(Json::episode, "episode", id, number, mode.lang, mode.dub, title, source, server)

    override suspend fun sources(id: String, number: String, mode: Mode, title: String) =
        call(Json::sources, "sources", id, number, mode.lang, mode.dub, title)

    override suspend fun servers(id: String, number: String, mode: Mode, title: String, source: String) =
        call(Json::servers, "servers", id, number, mode.lang, mode.dub, title, source)

    override suspend fun details(title: String) =
        pythonCall(metadataDispatcher, Json::details) { module().callAttr("details", title).toString() }

    override suspend fun subtitle(url: String, referer: String, origin: String) =
        call(Json::subtitle, "subtitle", url, referer, origin)

    override suspend fun proxyStart(url: String, referer: String, origin: String) =
        call(Json::url, "proxy_start", url, referer, origin)

    override suspend fun proxyStop() = call(Json::unit, "proxy_stop")

    override suspend fun library(view: String) = call(Json::library, "library", view)

    override suspend fun libraryUpsert(id: String, title: String, mode: Mode, total: String?) =
        call(Json::entry, "library_upsert", id, title, mode.lang, mode.libraryMode, total)

    override suspend fun libraryStatus(id: String, status: String) =
        call(Json::entry, "library_status", id, status)

    override suspend fun libraryFavorite(id: String, favorite: Boolean) =
        call(Json::entry, "library_favorite", id, favorite)

    override suspend fun libraryRemove(id: String) = call(Json::unit, "library_remove", id)

    override suspend fun progress(
        id: String, title: String, mode: Mode, episode: String,
        positionS: Double, durationS: Double, total: String?,
    ) = call(Json::progress, "progress", id, title, mode.lang, mode.libraryMode, episode, positionS, durationS, total)

    override suspend fun history(limit: Int) = call(Json::history, "history", limit)

    override suspend fun backupExport() = call(Json::backupText, "backup_export")

    override suspend fun backupImport(text: String) = call(Json::backupCounts, "backup_import", text)

    override suspend fun homeFeed(mode: Mode, allowStale: Boolean) =
        pythonCall(metadataDispatcher, Json::homeFeed) {
            module().callAttr("home_feed", mode.lang, mode.dub, allowStale).toString()
        }
}

/**
 * Runs one facade call on [dispatcher]; a failure becomes Reply.Err. Cancellation is rethrown so a
 * cancelled caller (a stale player resolve) stops instead of handling an Err it no longer wants.
 */
internal suspend fun <T> pythonCall(
    dispatcher: CoroutineDispatcher, decode: (String) -> Reply<T>, invoke: () -> String,
): Reply<T> = withContext(dispatcher) {
    try {
        decode(invoke())
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Reply.Err(e.message ?: e.javaClass.simpleName)
    }
}
