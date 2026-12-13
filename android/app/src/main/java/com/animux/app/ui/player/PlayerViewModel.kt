package com.animux.app.ui.player

import androidx.lifecycle.ViewModel
import com.animux.app.data.downloads.DownloadKey
import com.animux.app.data.downloads.OfflineCatalog
import com.animux.app.data.isPlayableUrl
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.ServerOption
import com.animux.app.data.Stream
import com.animux.app.data.SubtitleFile
import com.animux.app.data.libraryTotal
import com.animux.app.ui.resumeFinished
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

const val AUTO = "auto"
private const val TICK_MS = 10_000L

/** Episode numbers in numeric order ("12" < "12.5" < "13"); non-numeric ones go last. */
private fun ordered(numbers: List<String>): List<String> =
    numbers.distinct().sortedWith(compareBy<String>({ it.toDoubleOrNull() ?: Double.MAX_VALUE }, { it }))

private fun List<String>.indexOfEpisode(current: String): Int {
    val exact = indexOf(current)
    if (exact >= 0) return exact
    val value = current.toDoubleOrNull() ?: return -1
    return indexOfFirst { it.toDoubleOrNull() == value }
}

fun nextEpisode(numbers: List<String>, current: String): String? {
    val list = ordered(numbers)
    val i = list.indexOfEpisode(current)
    return if (i < 0) null else list.getOrNull(i + 1)
}

fun previousEpisode(numbers: List<String>, current: String): String? {
    val list = ordered(numbers)
    val i = list.indexOfEpisode(current)
    return if (i <= 0) null else list[i - 1]
}

/** A failed resolve with no network and no download of that episode. */
const val OFFLINE_NOT_DOWNLOADED = "sin conexión y sin descarga"

/** Same rule as the desktop orchestrator (`_is_hls_result`). */
fun isHls(stream: Stream): Boolean =
    stream.url.substringBefore('?').lowercase().endsWith(".m3u8") || "m3u8" in stream.ext.lowercase()

data class PlayerState(
    val title: String = "",
    val episode: String = "",
    val mode: Mode = Mode.SUB_ES,
    val source: String = AUTO,
    val server: String = AUTO,
    /** Terminal-style line while resolving: `probando fuentes…`. */
    val status: String = "",
    val resolving: Boolean = false,
    /** What failed, e.g. `fuentes: todas fallaron`; the screen offers reintentar and cambiar fuente. */
    val error: String? = null,
    val stream: Stream? = null,
    val hls: Boolean = false,
    val ready: Boolean = false,
    val playing: Boolean = false,
    val positionS: Double = 0.0,
    val durationS: Double = 0.0,
    val bufferedS: Double = 0.0,
    val audio: List<AudioTrack> = emptyList(),
    val hasSubtitles: Boolean = false,
    val subtitlesOn: Boolean = false,
    val subtitleLang: String = "",
    val videoHeight: Int = 0,
    val watched: Boolean = false,
    val next: String? = null,
    val previous: String? = null,
    val nextLoading: Boolean = false,
    val nextReady: Boolean = false,
    val servers: List<ServerOption>? = null,
    val serversLoading: Boolean = false,
    val serversError: String? = null,
)

private data class Target(
    val id: String, val title: String, val episode: String, val mode: Mode, val source: String, val server: String,
)

private data class PreloadKey(val id: String, val episode: String, val source: String, val server: String)

private val Target.key get() = PreloadKey(id, episode, source, server)

private class Preload(val key: PreloadKey, val reply: Deferred<Reply<Stream>>)

/**
 * The player's state machine. Every open bumps [generation]; replies from an older generation are
 * dropped (and a proxy they started is stopped), because Python calls cannot be interrupted.
 */
class PlayerViewModel(
    private val backend: AnimuxBackend,
    val engine: PlaybackEngine,
    dispatcher: CoroutineDispatcher,
    private val clock: () -> Long = System::currentTimeMillis,
    private val log: (String) -> Unit = {},
    private val offline: OfflineCatalog = OfflineCatalog.NONE,
    /** Whether any network is up; only used to word a failed resolve ("sin conexión y sin descarga"). */
    private val online: () -> Boolean = { true },
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    // Outlives onCleared: the last progress write and proxy_stop must run after the screen is gone.
    private val cleanup = CoroutineScope(SupervisorJob() + dispatcher)
    private val _state = MutableStateFlow(PlayerState())
    val state: StateFlow<PlayerState> = _state

    private var generation = 0
    private var target: Target? = null
    private var resolveJob: Job? = null
    private var tickJob: Job? = null
    private var nextJob: Job? = null
    private var preload: Preload? = null
    private var numbers: List<String>? = null
    private var numbersFor: Pair<String, Mode>? = null
    private var stopped = false
    /** Where to reopen after onStop, retry or a server change. */
    private var resumeAtS: Double? = null
    private var openedAt = 0L
    /** The stream now loading came from the preload: an expired URL gets one fresh resolve before an error. */
    private var playingPreloaded = false
    // One proxy at a time: a start and its stale-check stop are atomic against other proxy calls.
    private val proxyLock = Mutex()
    private val writes = Mutex()

    init { engine.listener = ::onEngine }

    fun open(id: String, title: String, episode: String, mode: Mode, source: String = AUTO, server: String = AUTO) =
        openAt(Target(id, title, episode, mode, source, server), null)

    fun retry() { target?.let { openAt(it, resumeAtS) } }

    fun next() {
        val t = target ?: return
        val n = _state.value.next ?: return
        openAt(t.copy(episode = n, server = AUTO), null)
    }

    fun previous() {
        val t = target ?: return
        val p = _state.value.previous ?: return
        openAt(t.copy(episode = p, server = AUTO), null)
    }

    fun selectServer(candidateId: String) {
        val t = target ?: return
        openAt(t.copy(server = candidateId), if (_state.value.ready) engine.positionS else resumeAtS)
    }

    private fun openAt(t: Target, startS: Double?) {
        val before = target
        val previous = _state.value
        leaveCurrent()
        val gen = ++generation
        stopped = false
        target = t
        resumeAtS = startS
        if (preload?.key != t.key) dropPreload()
        val list = numbers?.takeIf { numbersFor == t.id to t.mode }
        val sameEpisode = before?.episode == t.episode && before.source == t.source
        val label = if (t.source == AUTO) "fuentes" else t.source
        _state.value = PlayerState(
            title = t.title, episode = t.episode, mode = t.mode, source = t.source, server = t.server,
            status = "probando $label…", resolving = true,
            next = list?.let { nextEpisode(it, t.episode) }, previous = list?.let { previousEpisode(it, t.episode) },
            servers = previous.servers.takeIf { sameEpisode },
        )
        openedAt = clock()
        log("OPEN gen=$gen ep=${t.episode} mode=${t.mode.name} source=${t.source} server=${t.server} start=$startS")
        resolveJob = scope.launch { resolve(gen, t, startS, label) }
    }

    /** Before every open and on stop: save the playing episode's position, release the player. */
    private fun leaveCurrent() {
        resolveJob?.cancel()
        tickJob?.cancel()
        nextJob?.cancel()
        val t = target
        if (t != null && _state.value.ready) report(t)
        engine.release()
    }

    private fun stale(gen: Int) = gen != generation

    private suspend fun resolve(gen: Int, t: Target, startOverride: Double?, label: String, fresh: Boolean = false) {
        proxyLock.withLock { backend.proxyStop() }
        if (stale(gen)) return
        val startS = startOverride ?: savedStart(t)
        if (stale(gen)) return
        val downloaded = downloadedMeta(t, t.episode)
        if (downloaded != null) {
            log("RESOLVE offline ep=${t.episode} start=$startS")
            playingPreloaded = false
            _state.update { it.copy(resolving = false, status = "cargando descarga…", stream = null, hls = false) }
            engine.prepare(
                PlaybackRequest(
                    url = "", hls = false, subtitlePath = downloaded.subtitlePath, subtitleMime = downloaded.subtitleMime,
                    audioLang = downloaded.audioLang, startS = startS,
                    subtitleLang = downloaded.subtitleLang.ifEmpty { t.mode.lang },
                    subtitlesByDefault = downloaded.subtitlesByDefault,
                    downloadId = downloaded.key.id,
                ),
            )
            return
        }
        val (reply, preloaded) = if (fresh) resolveFresh(t) to false else streamFor(t)
        val stream = when (reply) {
            is Reply.Ok -> reply.value
            is Reply.Err -> return fail(gen, if (online()) "$label: ${reply.message}" else OFFLINE_NOT_DOWNLOADED)
        }
        if (stale(gen)) return
        val name = stream.source.ifEmpty { label }
        if (stream.ext.equals("html", ignoreCase = true)) return fail(gen, "$name: solo ofrece reproductor web")
        var sub: SubtitleFile? = null
        if (stream.subtitleUrl.isNotEmpty()) {
            _state.update { it.copy(status = "descargando subtítulos…") }
            when (val r = backend.subtitle(stream.subtitleUrl, stream.referer, stream.origin)) {
                is Reply.Ok -> sub = r.value
                is Reply.Err -> log("SUBTITLE error=${r.message}")
            }
            if (stale(gen)) return
        }
        val hls = isHls(stream)
        val url = if (!hls) stream.url else {
            _state.update { it.copy(status = "iniciando proxy…") }
            val r = startProxy(gen, stream)
            if (stale(gen)) return
            when (r) {
                is Reply.Ok -> r.value
                is Reply.Err -> {
                    if (preloaded) {
                        log("PRELOAD stale ep=${t.episode} proxy=${r.message}: resolving again")
                        return resolve(gen, t, startS, label, fresh = true)
                    }
                    return fail(gen, "proxy: ${r.message}")
                }
            }
        }
        if (!isPlayableUrl(url)) return fail(gen, "$name: URL de stream inválida")
        log(
            "RESOLVE ok ms=${clock() - openedAt} ep=${t.episode} source=${stream.source} server=${stream.serverLabel} " +
                "ext=${stream.ext} hls=$hls audio=${stream.audioLang} sub=${sub?.mime.orEmpty()} start=$startS",
        )
        playingPreloaded = preloaded
        _state.update { it.copy(resolving = false, status = "cargando video…", stream = stream, hls = hls) }
        engine.prepare(
            PlaybackRequest(
                url = url, hls = hls, subtitlePath = sub?.path.orEmpty(), subtitleMime = sub?.mime.orEmpty(),
                audioLang = stream.audioLang, startS = startS,
                referer = stream.referer, origin = stream.origin, subtitleLang = t.mode.lang,
                subtitlesByDefault = !t.mode.dub,
            ),
        )
    }

    /** Runs even if the resolve was cancelled, so a proxy started for a stale generation is always stopped. */
    private suspend fun startProxy(gen: Int, stream: Stream): Reply<String> = withContext(NonCancellable) {
        proxyLock.withLock {
            val r = backend.proxyStart(stream.url, stream.referer, stream.origin)
            if (r is Reply.Ok && stale(gen)) {
                log("PROXY stale gen=$gen: stopped")
                backend.proxyStop()
            }
            r
        }
    }

    /**
     * `progress[episode]`, else `resume` when it is this episode and not finished, else 0. Python drops
     * `progress[ep]` at 90 % but keeps `resume` there, so a watched episode must not reopen in its credits.
     */
    private suspend fun savedStart(t: Target): Double = when (val r = backend.library("all")) {
        is Reply.Ok -> {
            val entry = r.value.firstOrNull { it.id == t.id }
            val resume = entry?.resume?.takeIf { it.episode == t.episode && !resumeFinished(entry, it) }
            entry?.progress?.get(t.episode) ?: resume?.positionS ?: 0.0
        }
        is Reply.Err -> { log("LIBRARY error=${r.message}"); 0.0 }
    }

    /**
     * The preloaded next episode when its key matches (second = true); otherwise, or if the preload
     * failed, a fresh resolve.
     */
    private suspend fun streamFor(t: Target): Pair<Reply<Stream>, Boolean> {
        val p = preload
        if (p != null && p.key == t.key) {
            preload = null
            val r = p.reply.await()
            if (r is Reply.Ok) { log("PRELOAD used ep=${t.episode}"); return r to true }
        }
        return resolveFresh(t) to false
    }

    /** A finished download for [episode], used only when no source or server was picked by hand. */
    private fun downloadedMeta(t: Target, episode: String) =
        if (t.source == AUTO && t.server == AUTO) offline.meta(DownloadKey(t.id, t.mode, episode).id) else null

    private suspend fun resolveFresh(t: Target): Reply<Stream> =
        backend.episode(t.id, t.episode, t.mode, t.title, t.source, t.server)

    private fun fail(gen: Int, message: String) {
        if (stale(gen)) return
        log("RESOLVE error ms=${clock() - openedAt} $message")
        _state.update { it.copy(resolving = false, status = "", error = message) }
    }

    private fun dropPreload() {
        preload?.reply?.cancel()
        preload = null
    }

    private fun onEngine(e: EngineEvent) {
        val t = target ?: return
        if (stopped) return
        when (e) {
            EngineEvent.Ready -> {
                if (_state.value.ready) return
                log("READY ms=${clock() - openedAt} ep=${t.episode}")
                _state.update { it.copy(ready = true, status = "", error = null, durationS = engine.durationS) }
                prepareNext(generation, t)
            }
            is EngineEvent.Playing -> {
                _state.update { it.copy(playing = e.playing) }
                if (e.playing) startTicks(t) else {
                    tickJob?.cancel()
                    if (!e.playWhenReady && _state.value.ready) report(t) // paused
                }
            }
            EngineEvent.Ended -> {
                tickJob?.cancel()
                // next() saves this episode's final position on its way out.
                if (_state.value.next != null) next() else report(t)
            }
            is EngineEvent.Failed -> {
                tickJob?.cancel()
                if (!_state.value.ready && playingPreloaded) {
                    // A preloaded URL can expire while the previous episode plays: resolve it once more.
                    playingPreloaded = false
                    log("PRELOAD stale ep=${t.episode} player=${e.message}: resolving again")
                    openAt(t, resumeAtS)
                    return
                }
                if (_state.value.ready) report(t)
                log("PLAYER failed ${e.message}")
                _state.update { it.copy(error = "reproductor: ${e.message}", playing = false, ready = false) }
            }
            is EngineEvent.Tracks -> _state.update {
                it.copy(
                    audio = e.audio, hasSubtitles = e.hasSubtitles, subtitlesOn = e.subtitlesOn,
                    subtitleLang = e.subtitleLang, videoHeight = e.videoHeight,
                )
            }
        }
    }

    private fun startTicks(t: Target) {
        tickJob?.cancel()
        tickJob = scope.launch {
            while (true) {
                delay(TICK_MS)
                report(t)
            }
        }
    }

    private fun report(t: Target) = positionFor(t, engine.positionS, engine.durationS)

    /** Saves the position of the current episode (every 10 s, on pause and on stop). */
    fun onPosition(positionS: Double, durationS: Double) { target?.let { positionFor(it, positionS, durationS) } }

    private fun positionFor(t: Target, positionS: Double, durationS: Double) {
        if (t == target) resumeAtS = positionS
        // Unknown duration: send 0 so Python never takes a 90 % decision on it.
        val duration = if (durationS.isFinite() && durationS > 0) durationS else 0.0
        // The fresh list wins over the stored total (an airing show grows); null = list not loaded
        // yet, and Python then keeps whatever total the entry has.
        val total = numbers?.takeIf { numbersFor == t.id to t.mode }?.let(::libraryTotal)
        cleanup.launch {
            writes.withLock {
                when (val r = backend.progress(t.id, t.title, t.mode, t.episode, positionS, duration, total)) {
                    is Reply.Ok -> if (r.value.watched) {
                        val now = target
                        if (now?.id == t.id && now.episode == t.episode && !_state.value.watched) {
                            log("WATCHED ep=${t.episode}")
                            _state.update { it.copy(watched = true) }
                        }
                    }
                    is Reply.Err -> log("PROGRESS error=${r.message}")
                }
            }
        }
    }

    /** Once READY: load the list for prev/next, then resolve the next episode in the background (no proxy). */
    private fun prepareNext(gen: Int, t: Target) {
        nextJob?.cancel()
        nextJob = scope.launch {
            val list = numbers?.takeIf { numbersFor == t.id to t.mode }
                ?: when (val r = backend.episodes(t.id, t.mode, t.title)) {
                    is Reply.Ok -> r.value.also { numbers = it; numbersFor = t.id to t.mode }
                    is Reply.Err -> {
                        log("EPISODES error=${r.message}")
                        // Offline: prev/next walk the downloaded episodes only (not cached, so online gets the full list).
                        offline.episodes(t.id, t.mode).takeIf { it.isNotEmpty() } ?: return@launch
                    }
                }
            if (stale(gen)) return@launch
            val next = nextEpisode(list, t.episode)
            _state.update { it.copy(next = next, previous = previousEpisode(list, t.episode), nextLoading = next != null) }
            if (next == null) return@launch
            if (downloadedMeta(t.copy(server = AUTO), next) != null) {
                _state.update { it.copy(nextLoading = false, nextReady = true) }
                return@launch
            }
            val key = PreloadKey(t.id, next, t.source, AUTO)
            val p = preload?.takeIf { it.key == key } ?: run {
                dropPreload()
                val started = clock()
                Preload(key, scope.async { backend.episode(t.id, next, t.mode, t.title, t.source, AUTO) }).also {
                    preload = it
                    it.reply.invokeOnCompletion { log("PRELOAD ep=$next ms=${clock() - started}") }
                }
            }
            val r = p.reply.await()
            if (stale(gen)) return@launch
            _state.update { it.copy(nextLoading = false, nextReady = r is Reply.Ok) }
        }
    }

    fun openServers() {
        val t = target ?: return
        if (_state.value.serversLoading || _state.value.servers != null) return
        _state.update { it.copy(serversLoading = true, serversError = null) }
        scope.launch {
            val r = backend.servers(t.id, t.episode, t.mode, t.title, t.source)
            if (target?.episode != t.episode) return@launch
            _state.update {
                when (r) {
                    is Reply.Ok -> it.copy(servers = r.value, serversLoading = false)
                    is Reply.Err -> it.copy(serversError = r.message, serversLoading = false)
                }
            }
        }
    }

    fun togglePlay() { if (_state.value.playing) engine.pause() else engine.play() }

    fun seekBy(deltaS: Double) = seekTo(engine.positionS + deltaS)

    fun seekTo(positionS: Double) {
        if (!_state.value.ready) return
        val d = engine.durationS
        val to = if (d > 0) positionS.coerceIn(0.0, d) else positionS.coerceAtLeast(0.0)
        log("SEEK from=${engine.positionS} to=$to")
        engine.seekTo(to)
        sample()
    }

    fun toggleSubtitles() = engine.setSubtitles(!_state.value.subtitlesOn)

    fun selectAudio(id: String) = engine.selectAudio(id)

    /** The screen polls this for the progress bar and the buffer line. */
    fun sample() {
        if (!_state.value.ready) return
        _state.update { it.copy(positionS = engine.positionS, durationS = engine.durationS, bufferedS = engine.bufferedS) }
    }

    /** The screen came back after onStop: reopen where it was. */
    fun onStart() {
        if (!stopped) return
        target?.let { openAt(it, resumeAtS) }
    }

    /** Not visible (and not in PiP): save the position, release the player, stop the proxy. */
    fun onStop() {
        if (stopped || target == null) return
        if (_state.value.ready) resumeAtS = engine.positionS
        val keep = resumeAtS
        leaveCurrent()
        resumeAtS = keep
        stopped = true
        generation++
        dropPreload()
        cleanup.launch { proxyLock.withLock { backend.proxyStop() } }
        _state.update { it.copy(ready = false, playing = false, resolving = false) }
        log("STOP ep=${target?.episode} at=$keep")
    }

    override fun onCleared() {
        onStop()
        scope.cancel()
    }
}
