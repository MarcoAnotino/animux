package com.animux.app.ui.player

import com.animux.app.FakeBackend
import com.animux.app.data.Mode
import com.animux.app.data.ProgressResult
import com.animux.app.data.Reply
import com.animux.app.data.Resume
import com.animux.app.data.Stream
import com.animux.app.data.SubtitleFile
import com.animux.app.data.downloads.DownloadKey
import com.animux.app.data.downloads.DownloadMeta
import com.animux.app.data.downloads.OfflineCatalog
import com.animux.app.entry
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private fun hls(ep: String, subtitle: String = "") = Stream(
    url = "https://cdn.example/ep$ep.m3u8", referer = "https://ref.example/", origin = "https://ref.example",
    extractor = "miruro", audioLang = "ja", subtitleUrl = subtitle, ext = "m3u8",
    cdnBytesPerSecond = 1_400_000.0, cdnRatio = 5.0, source = "miruro", serverLabel = "",
)

private fun mp4(ep: String) = Stream(
    url = "https://www.mp4upload.example/ep$ep.mp4", referer = "https://www.mp4upload.example/",
    origin = "https://www.mp4upload.example", extractor = "animeav1", audioLang = "es", subtitleUrl = "",
    ext = "mp4", cdnBytesPerSecond = 0.0, cdnRatio = 0.0, source = "animeav1", serverLabel = "mp4upload",
)

private fun local(ep: String) = "http://127.0.0.1:8000/ep$ep.m3u8"

/** Python calls cannot be interrupted: the fake's delays ignore cancellation, as the real lane does. */
private class PlayerBackend : FakeBackend() {
    val log = mutableListOf<String>()
    var stream: (episode: String) -> Reply<Stream> = { Reply.Ok(hls(it)) }
    var episodeDelayMs: (episode: String) -> Long = { 0 }
    var proxyDelayMs = 0L
    var subtitleReply: Reply<SubtitleFile> = Reply.Ok(SubtitleFile("/cache/sub-1.ass", "text/x-ssa"))
    val progressCalls = mutableListOf<Triple<String, Double, Double>>()
    val progressTotals = mutableListOf<String?>()
    var proxyFails: (url: String) -> Boolean = { false }

    override suspend fun episode(id: String, number: String, mode: Mode, title: String, source: String, server: String): Reply<Stream> {
        log += "episode:$number:$source:$server"
        val d = episodeDelayMs(number)
        if (d > 0) withContext(NonCancellable) { delay(d) }
        return stream(number)
    }

    override suspend fun subtitle(url: String, referer: String, origin: String): Reply<SubtitleFile> {
        log += "subtitle"
        return subtitleReply
    }

    override suspend fun proxyStart(url: String, referer: String, origin: String): Reply<String> {
        val ep = url.substringAfterLast("/ep").substringBefore(".m3u8")
        log += "proxyStart:$ep"
        if (proxyDelayMs > 0) withContext(NonCancellable) { delay(proxyDelayMs) }
        if (proxyFails(url)) return Reply.Err("403 expired")
        return Reply.Ok(local(ep))
    }

    override suspend fun proxyStop(): Reply<Unit> { log += "proxyStop"; return Reply.Ok(Unit) }

    override suspend fun progress(
        id: String, title: String, mode: Mode, episode: String, positionS: Double, durationS: Double, total: String?,
    ): Reply<ProgressResult> {
        progressCalls += Triple(episode, positionS, durationS)
        progressTotals += total
        return Reply.Ok(ProgressResult(entry(id), durationS > 0 && positionS >= 0.9 * durationS))
    }
}

private class FakeEngine : PlaybackEngine {
    override var listener: (EngineEvent) -> Unit = {}
    val prepared = mutableListOf<PlaybackRequest>()
    var releases = 0
    override var positionS = 0.0
    override var durationS = 0.0
    override var bufferedS = 0.0
    var playWhenReady = true

    override fun prepare(request: PlaybackRequest) { prepared += request; positionS = request.startS }
    override fun play() { playWhenReady = true; listener(EngineEvent.Playing(true, true)) }
    override fun pause() { playWhenReady = false; listener(EngineEvent.Playing(false, false)) }
    override fun seekTo(positionS: Double) { this.positionS = positionS }
    override fun setSubtitles(on: Boolean) {}
    override fun selectAudio(id: String) {}
    override fun release() { releases++ }

    fun emit(event: EngineEvent) = listener(event)
}

@OptIn(ExperimentalCoroutinesApi::class)
class PlayerViewModelTest {
    private val backend = PlayerBackend()
    private val engine = FakeEngine()

    private fun TestScope.vm() = PlayerViewModel(backend, engine, StandardTestDispatcher(testScheduler))

    private fun PlayerViewModel.openEp(ep: String, mode: Mode = Mode.SUB_EN, source: String = AUTO) =
        open("a1", "Frieren", ep, mode, source, AUTO)

    @Test fun staleResolveIsDropped() = runTest {
        backend.episodeDelayMs = { if (it == "1") 5_000 else 100 }
        val vm = vm()
        vm.openEp("1")
        advanceTimeBy(1_000) // ep 1 is still resolving
        vm.openEp("2")
        advanceUntilIdle()
        assertEquals(listOf(local("2")), engine.prepared.map { it.url })
        assertEquals("2", vm.state.value.episode)
    }

    @Test fun staleProxyIsStoppedAndNeverPlayed() = runTest {
        backend.proxyDelayMs = 1_000
        val vm = vm()
        vm.openEp("1")
        advanceTimeBy(500) // ep 1 is inside proxy_start
        vm.openEp("2")
        advanceUntilIdle()
        assertEquals(listOf(local("2")), engine.prepared.map { it.url })
        val proxyOps = backend.log.filter { it.startsWith("proxy") }
        assertEquals("proxyStart:2", proxyOps.last())
        val ep1 = proxyOps.indexOf("proxyStart:1")
        assertTrue("ep 1's proxy must be stopped: $proxyOps", ep1 >= 0 && proxyOps[ep1 + 1] == "proxyStop")
    }

    @Test fun resumeStartsAtSavedPosition() = runTest {
        backend.libraryReply = {
            Reply.Ok(listOf(entry("a1", resume = Resume("4", 300.0, 1400.0)).copy(progress = mapOf("3" to 842.0, "4" to 300.0))))
        }
        val vm = vm()
        vm.openEp("3"); advanceUntilIdle()
        assertEquals(842.0, engine.prepared.last().startS, 0.0)

        backend.libraryReply = { Reply.Ok(listOf(entry("a1", resume = Resume("4", 300.0, 1400.0)))) }
        vm.openEp("4"); advanceUntilIdle()
        assertEquals(300.0, engine.prepared.last().startS, 0.0)

        vm.openEp("5"); advanceUntilIdle()
        assertEquals(0.0, engine.prepared.last().startS, 0.0)

        // Back from onStop: reopen where it was.
        engine.emit(EngineEvent.Ready)
        engine.positionS = 185.0; engine.durationS = 1400.0
        vm.onStop(); advanceUntilIdle()
        assertTrue(engine.releases > 0)
        assertEquals("proxyStop", backend.log.last())
        assertEquals(Triple("5", 185.0, 1400.0), backend.progressCalls.last())
        vm.onStart(); advanceUntilIdle()
        assertEquals("5", vm.state.value.episode)
        assertEquals(185.0, engine.prepared.last().startS, 0.0)
    }

    @Test fun ninetyPercentMarksWatchedOnce() = runTest {
        val vm = vm()
        val marks = mutableListOf<Boolean>()
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { vm.state.collect { marks += it.watched } }
        vm.openEp("1"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready)
        engine.durationS = 1400.0; engine.positionS = 1000.0
        engine.emit(EngineEvent.Playing(true, true))
        advanceTimeBy(10_001); runCurrent()
        assertEquals(1, backend.progressCalls.size)
        assertFalse(vm.state.value.watched)

        engine.positionS = 1300.0
        advanceTimeBy(10_000); runCurrent()
        assertTrue(vm.state.value.watched)
        engine.positionS = 1310.0
        advanceTimeBy(10_000); runCurrent()
        assertEquals(3, backend.progressCalls.size)
        assertEquals("watched flips once", 1, marks.zipWithNext().count { (a, b) -> !a && b })

        // Pause reports at once; an unknown duration is sent as 0.
        engine.durationS = 0.0
        engine.pause(); runCurrent()
        assertEquals(Triple("1", 1310.0, 0.0), backend.progressCalls.last())
        advanceTimeBy(30_000); runCurrent()
        assertEquals("no ticks while paused", 4, backend.progressCalls.size)
    }

    @Test fun nextEpisodeAfterDecimal() = runTest {
        assertEquals("13", nextEpisode(listOf("13", "12", "12.5"), "12.5"))
        assertEquals("12", previousEpisode(listOf("12", "12.5", "13"), "12.5"))
        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("12", "12.5", "13")) }
        val vm = vm()
        vm.openEp("12.5"); advanceUntilIdle()
        assertNull("no preload before READY", backend.log.firstOrNull { it.startsWith("episode:13") })
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        val s = vm.state.value
        assertEquals("13", s.next)
        assertEquals("12", s.previous)
        assertTrue(s.nextReady)
        // Preload resolves only: no proxy for ep 13 until it plays.
        assertEquals(1, backend.log.count { it == "episode:13:auto:auto" })
        assertFalse(backend.log.contains("proxyStart:13"))

        vm.next(); advanceUntilIdle()
        assertEquals(local("13"), engine.prepared.last().url)
        assertEquals("13", vm.state.value.episode)
        assertEquals("cached stream is reused", 1, backend.log.count { it.startsWith("episode:13") })
    }

    @Test fun lastEpisodeHasNoNext() = runTest {
        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("12", "12.5", "13")) }
        assertNull(nextEpisode(listOf("12", "12.5", "13"), "13"))
        val vm = vm()
        vm.openEp("13"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        assertNull(vm.state.value.next)
        assertEquals("12.5", vm.state.value.previous)
        assertEquals(1, backend.log.count { it.startsWith("episode:") })
        engine.emit(EngineEvent.Ended); vm.next(); advanceUntilIdle()
        assertEquals(1, engine.prepared.size)
        assertEquals("13", vm.state.value.episode)
    }

    @Test fun directMp4SkipsProxy() = runTest {
        backend.stream = { Reply.Ok(mp4(it)) }
        val vm = vm()
        vm.openEp("1", Mode.DUB_ES, "animeav1"); advanceUntilIdle()
        assertFalse(backend.log.any { it.startsWith("proxyStart") })
        assertFalse(backend.log.contains("subtitle"))
        val r = engine.prepared.single()
        assertEquals("https://www.mp4upload.example/ep1.mp4", r.url)
        assertFalse(r.hls)
        assertEquals("https://www.mp4upload.example/", r.referer)
        assertEquals("https://www.mp4upload.example", r.origin)
        assertEquals("es", r.audioLang)
    }

    @Test fun subtitledHlsGoesThroughProxyWithSubtitle() = runTest {
        backend.stream = { Reply.Ok(hls(it, subtitle = "https://subs.example/x.jpeg")) }
        val vm = vm()
        vm.openEp("1"); advanceUntilIdle()
        val r = engine.prepared.single()
        assertEquals(local("1"), r.url)
        assertTrue(r.hls)
        assertEquals("/cache/sub-1.ass", r.subtitlePath)
        assertEquals("text/x-ssa", r.subtitleMime)
        assertEquals("ja", r.audioLang)
        assertEquals(listOf("proxyStop", "episode:1:auto:auto", "subtitle", "proxyStart:1"), backend.log)
    }

    @Test fun localSchemeStreamsAreRefused() = runTest {
        backend.stream = { Reply.Ok(mp4(it).copy(url = "file:///data/data/com.animux.app/files/library.json")) }
        val vm = vm()
        vm.openEp("1", Mode.DUB_ES, "animeav1"); advanceUntilIdle()
        assertTrue(engine.prepared.isEmpty())
        assertTrue(vm.state.value.error!!, vm.state.value.error!!.contains("URL de stream inválida"))
    }

    @Test fun errorShowsRetryAndChangeSource() = runTest {
        backend.stream = { Reply.Err("todas las fuentes fallaron") }
        val vm = vm()
        vm.openEp("1")
        assertEquals("probando fuentes…", vm.state.value.status)
        advanceUntilIdle()
        val error = vm.state.value.error
        assertNotNull(error)
        assertTrue(error!!, error.contains("fuentes") && error.contains("todas las fuentes fallaron"))
        assertTrue(engine.prepared.isEmpty())

        vm.openEp("1", source = "jkanime")
        assertEquals("probando jkanime…", vm.state.value.status)
        assertNull(vm.state.value.error)
        advanceUntilIdle()
        assertTrue(vm.state.value.error!!.contains("jkanime"))

        backend.stream = { Reply.Ok(hls(it)) }
        vm.retry(); advanceUntilIdle()
        assertNull(vm.state.value.error)
        assertEquals(local("1"), engine.prepared.single().url)
        assertEquals(2, backend.log.count { it == "episode:1:jkanime:auto" })
    }

    @Test fun watchedEpisodeReopensFromStart() = runTest {
        // Left in the credits: Python dropped progress[3] but resume still points at 1300 of 1400.
        backend.libraryReply = { Reply.Ok(listOf(entry("a1", resume = Resume("3", 1300.0, 1400.0)))) }
        val vm = vm()
        vm.openEp("3"); advanceUntilIdle()
        assertEquals(0.0, engine.prepared.last().startS, 0.0)

        // Last episode ended (resume at full duration) or marked watched: start over too.
        backend.libraryReply = {
            Reply.Ok(listOf(entry("a1", resume = Resume("4", 500.0, 1400.0), watched = listOf("4"))))
        }
        vm.openEp("4"); advanceUntilIdle()
        assertEquals(0.0, engine.prepared.last().startS, 0.0)

        // A real half-way resume still works.
        backend.libraryReply = { Reply.Ok(listOf(entry("a1", resume = Resume("5", 600.0, 1400.0)))) }
        vm.openEp("5"); advanceUntilIdle()
        assertEquals(600.0, engine.prepared.last().startS, 0.0)
    }

    @Test fun preloadedStreamRejectedByProxyIsResolvedAgain() = runTest {
        var resolves = 0
        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        backend.stream = { ep -> if (ep == "2") resolves++; Reply.Ok(hls(ep).copy(url = "https://cdn.example/ep$ep.m3u8?sig=${if (ep == "2") resolves else 0}")) }
        val vm = vm()
        vm.openEp("1"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        assertTrue(vm.state.value.nextReady)
        // The preloaded URL (sig=1) has expired by the time ep 2 plays.
        backend.proxyFails = { it.endsWith("sig=1") }
        vm.next(); advanceUntilIdle()
        assertEquals(2, backend.log.count { it.startsWith("episode:2") })
        assertNull(vm.state.value.error)
        assertEquals(local("2"), engine.prepared.last().url)
    }

    @Test fun preloadedStreamFailingInPlayerIsResolvedAgainOnce() = runTest {
        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        val vm = vm()
        vm.openEp("1"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        vm.next(); advanceUntilIdle()
        assertEquals(1, backend.log.count { it.startsWith("episode:2") })
        // Before READY the CDN refuses the preloaded URL: one fresh resolve, no error yet.
        engine.emit(EngineEvent.Failed("ERROR_CODE_IO_BAD_HTTP_STATUS")); advanceUntilIdle()
        assertNull(vm.state.value.error)
        assertEquals(2, backend.log.count { it.startsWith("episode:2") })
        // A fresh stream that fails too is a real error: shown, not retried forever.
        engine.emit(EngineEvent.Failed("ERROR_CODE_IO_BAD_HTTP_STATUS")); advanceUntilIdle()
        assertNotNull(vm.state.value.error)
        assertEquals(2, backend.log.count { it.startsWith("episode:2") })
    }

    @Test fun unknownTotalIsSentAsNull() = runTest {
        val vm = vm() // library has no entry, episodes() is empty
        vm.openEp("1"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        vm.onPosition(100.0, 1400.0); advanceUntilIdle()
        assertNull(backend.progressTotals.last())

        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "3")) }
        val vm2 = vm()
        vm2.openEp("1"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        vm2.onPosition(100.0, 1400.0); advanceUntilIdle()
        assertEquals("3", backend.progressTotals.last())
    }

    @Test fun progressSendsLastEpisodeNumberFromTheFreshListOverTheStoredTotal() = runTest {
        // Stored total 5 is stale (airing show); the list now ends at 13 with a 12.5 special (count 14).
        backend.libraryReply = { Reply.Ok(listOf(entry("a1", total = 5))) }
        backend.episodesReply = { _, _, _ -> Reply.Ok((1..12).map { it.toString() } + listOf("12.5", "13")) }
        val vm = vm()
        vm.openEp("7"); advanceUntilIdle()
        engine.emit(EngineEvent.Ready); advanceUntilIdle()
        vm.onPosition(100.0, 1400.0); advanceUntilIdle()
        assertEquals("13", backend.progressTotals.last())
    }

    @Test fun progressBeforeTheListLoadsLeavesTheStoredTotalAlone() = runTest {
        backend.libraryReply = { Reply.Ok(listOf(entry("a1", total = 5))) }
        val vm = vm()
        vm.openEp("1"); advanceUntilIdle()
        // Not READY yet, so the list was never requested: null lets Python keep the stored total.
        vm.onPosition(10.0, 1400.0); advanceUntilIdle()
        assertNull(backend.progressTotals.last())
    }

    @Test fun dubStartsWithSubtitlesOffSubStartsWithThemOn() = runTest {
        backend.stream = { Reply.Ok(hls(it, subtitle = "https://subs.example/x.vtt")) }
        val vm = vm()
        vm.openEp("1", Mode.SUB_EN); advanceUntilIdle()
        assertTrue(engine.prepared.last().subtitlesByDefault)
        vm.openEp("1", Mode.DUB_EN); advanceUntilIdle()
        assertFalse(engine.prepared.last().subtitlesByDefault)
    }

    // ---- offline playback (downloads) ----

    private class FakeOffline(val metas: List<DownloadMeta>) : OfflineCatalog {
        override fun meta(id: String) = metas.firstOrNull { it.key.id == id }
        override fun episodes(seriesId: String, mode: Mode) =
            metas.filter { it.seriesId == seriesId && it.mode == mode }.map { it.episode }
    }

    private fun downloaded(ep: String, mode: Mode = Mode.SUB_EN) = DownloadMeta(
        seriesId = "a1", seriesTitle = "Frieren", mode = mode, episode = ep,
        subtitlePath = "/data/subs/$ep.ass", subtitleMime = "text/x-ssa", subtitleLang = mode.lang,
        audioLang = "ja", referer = "", origin = "", subtitlesByDefault = !mode.dub,
    )

    private fun TestScope.offlineVm(vararg eps: String, online: Boolean = false) = PlayerViewModel(
        backend, engine, StandardTestDispatcher(testScheduler),
        offline = FakeOffline(eps.map { downloaded(it) }), online = { online },
    )

    @Test fun downloadedEpisodePlaysWithoutResolveOrProxy() = runTest {
        val vm = offlineVm("3")
        vm.openEp("3")
        advanceUntilIdle()
        assertTrue(backend.log.none { it.startsWith("episode") || it.startsWith("proxyStart") || it == "subtitle" })
        val request = engine.prepared.single()
        assertEquals(DownloadKey("a1", Mode.SUB_EN, "3").id, request.downloadId)
        assertEquals("/data/subs/3.ass", request.subtitlePath)
        assertEquals("text/x-ssa", request.subtitleMime)
        assertTrue(request.subtitlesByDefault)
        assertNull(vm.state.value.error)
    }

    @Test fun explicitSourceChoiceStillResolvesOnline() = runTest {
        val vm = offlineVm("3", online = true)
        vm.openEp("3", source = "miruro")
        advanceUntilIdle()
        assertTrue(backend.log.any { it.startsWith("episode:3:miruro") })
        assertEquals("", engine.prepared.single().downloadId)
    }

    @Test fun offlineNextOffersOnlyDownloadedEpisodes() = runTest {
        backend.episodesReply = { _, _, _ -> Reply.Err("sin conexión") }
        val vm = offlineVm("1", "2", "4")
        vm.openEp("2")
        advanceUntilIdle()
        engine.emit(EngineEvent.Ready)
        advanceUntilIdle()
        assertEquals("4", vm.state.value.next)
        assertEquals("1", vm.state.value.previous)
        assertTrue(vm.state.value.nextReady)
        assertTrue(backend.log.none { it.startsWith("episode:4") })
    }

    @Test fun downloadedNextIsNotPreloadedOverTheNetwork() = runTest {
        backend.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "3")) }
        val vm = offlineVm("1", "2", online = true)
        vm.openEp("1")
        advanceUntilIdle()
        engine.emit(EngineEvent.Ready)
        advanceUntilIdle()
        assertEquals("2", vm.state.value.next)
        assertTrue(vm.state.value.nextReady)
        assertTrue(backend.log.none { it.startsWith("episode:") })
    }

    @Test fun notDownloadedAndNoNetworkShowsOfflineMessage() = runTest {
        backend.stream = { Reply.Err("Ninguna fuente devolvió el episodio. miruro: timed out") }
        val vm = offlineVm("1", online = false)
        vm.openEp("5")
        advanceUntilIdle()
        assertEquals("sin conexión y sin descarga", vm.state.value.error)
    }

    @Test fun resolveErrorWithNetworkKeepsTheProviderMessage() = runTest {
        backend.stream = { Reply.Err("timed out") }
        val vm = offlineVm(online = true)
        vm.openEp("5")
        advanceUntilIdle()
        assertEquals("fuentes: timed out", vm.state.value.error)
    }

    @Test fun progressIsStillReportedForOfflinePlayback() = runTest {
        val vm = offlineVm("3")
        vm.openEp("3")
        advanceUntilIdle()
        engine.durationS = 1400.0
        engine.emit(EngineEvent.Ready)
        engine.positionS = 700.0
        vm.onStop()
        advanceUntilIdle()
        assertEquals(Triple("3", 700.0, 1400.0), backend.progressCalls.last())
    }
}
