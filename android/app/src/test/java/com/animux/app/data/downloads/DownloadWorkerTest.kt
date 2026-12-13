package com.animux.app.data.downloads

import com.animux.app.FakeBackend
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Stream
import com.animux.app.data.SubtitleFile
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

private fun stream(url: String = "https://cdn.example/master.m3u8", subtitle: String = "", ext: String = "m3u8") =
    Stream(url, "https://site.example/", "https://site.example", "miruro", "ja", subtitle, ext, 0.0, 0.0, "miruro", "kiwi")

/** Records calls; each id answers with the next outcome in its script (default Done). */
private class FakeDownloader(val log: MutableList<String>) : MediaDownloader {
    val outcomes = mutableMapOf<String, ArrayDeque<DownloadOutcome>>()
    val completed = mutableSetOf<String>()
    val metas = mutableMapOf<String, DownloadMeta>()
    var ready = true
    override suspend fun download(
        id: String, stream: Stream, meta: DownloadMeta, hd: Boolean, onProgress: (Long, Float) -> Unit,
    ): DownloadOutcome {
        log += "download:${meta.episode}"
        metas[id] = meta
        onProgress(10, 50f)
        val outcome = outcomes[id]?.removeFirstOrNull() ?: DownloadOutcome.Done
        if (outcome == DownloadOutcome.Done) completed += id
        return outcome
    }
    override fun remove(id: String) { log += "remove:$id"; completed -= id }
    override fun completedIds(): Set<String> = completed.toSet()
    override fun bytesUsed(): Long = 0
    override fun networkReady(): Boolean = ready
}

class DownloadWorkerTest {
    @get:Rule val tmp = TemporaryFolder()

    private val log = mutableListOf<String>()
    private val backend = object : FakeBackend() {
        override suspend fun episode(id: String, number: String, mode: Mode, title: String, source: String, server: String): Reply<Stream> {
            log += "resolve:$number"; return episodeReply(id, number, mode)
        }
    }.apply { episodeReply = { _, _, _ -> Reply.Ok(stream()) } }
    private val downloader = FakeDownloader(log)
    private val queue by lazy { DownloadQueue(File(tmp.root, "queue.json")) }
    private val subs by lazy { File(tmp.root, "subs") }
    private var free = 50_000_000_000L

    private fun worker() = DownloadWorker(queue, backend, downloader, subs, freeBytes = { free }, hd = { false })
    private fun key(ep: String) = DownloadKey("miruro:1", Mode.SUB_EN, ep)
    private fun enqueue(vararg eps: String) = queue.add(eps.map(::key), mapOf("miruro:1" to "Frieren"))

    @Test fun resolvesEachEpisodeJustBeforeDownloading() = runTest {
        enqueue("1", "2")
        worker().runUntilEmpty()
        assertEquals(listOf("resolve:1", "download:1", "resolve:2", "download:2"), log)
        assertTrue(queue.entries().isEmpty())
        assertEquals(setOf(key("1").id, key("2").id), downloader.completed)
    }

    @Test fun expiredDownloadIsRetriedOnceWithAFreshResolve() = runTest {
        enqueue("1")
        downloader.outcomes[key("1").id] = ArrayDeque(listOf(DownloadOutcome.Expired))
        worker().runUntilEmpty()
        assertEquals(listOf("resolve:1", "download:1", "resolve:1", "download:1"), log)
        assertTrue(queue.entries().isEmpty())
        assertTrue(key("1").id in downloader.completed)
    }

    @Test fun secondFailureMarksTheEntryFailedAndMovesOn() = runTest {
        enqueue("1", "2")
        downloader.outcomes[key("1").id] = ArrayDeque(listOf(DownloadOutcome.Failed("x"), DownloadOutcome.Failed("y")))
        val w = worker()
        w.runUntilEmpty()
        val left = queue.entries()
        assertEquals(listOf(key("1")), left.map { it.key })
        assertTrue(left.single().failed)
        assertEquals(2, left.single().attempts)
        assertTrue(key("2").id in downloader.completed)
        assertEquals("Frieren ep 1: y", w.state.value.message)
    }

    @Test fun resolveErrorCountsAsAFailedAttempt() = runTest {
        enqueue("1")
        backend.episodeReply = { _, _, _ -> Reply.Err("sin fuentes") }
        worker().runUntilEmpty()
        assertEquals(listOf("resolve:1", "resolve:1"), log)
        assertTrue(queue.entries().single().failed)
    }

    @Test fun nonHttpsStreamIsRefusedWithoutDownloading() = runTest {
        enqueue("1")
        backend.episodeReply = { _, _, _ -> Reply.Ok(stream(url = "http://x/v.mp4", ext = "mp4")) }
        val w = worker()
        w.runUntilEmpty()
        assertTrue(log.none { it.startsWith("download") })
        assertTrue(queue.entries().single().failed)
        assertEquals("Frieren ep 1: URL de descarga no segura", w.state.value.message)
    }

    @Test fun webPlayerOnlySourcesFailWithoutDownloading() = runTest {
        enqueue("1")
        backend.episodeReply = { _, _, _ -> Reply.Ok(stream(url = "https://megaplay.example/e/1", ext = "html")) }
        worker().runUntilEmpty()
        assertTrue(log.none { it.startsWith("download") })
        assertTrue(queue.entries().single().failed)
    }

    @Test fun lowSpaceStopsTheQueueWithAMessage() = runTest {
        enqueue("1", "2")
        free = 500_000_000
        val w = worker()
        w.runUntilEmpty()
        assertTrue(log.isEmpty())
        assertEquals(2, queue.entries().size)
        assertFalse(queue.entries().any { it.failed })
        assertEquals("poco espacio: libera al menos 1 GB", w.state.value.message)
    }

    @Test fun noAllowedNetworkStopsWithoutResolving() = runTest {
        enqueue("1")
        downloader.ready = false
        val w = worker()
        w.runUntilEmpty()
        assertTrue(log.isEmpty())
        assertEquals(1, queue.entries().size)
        assertEquals("esperando wi-fi", w.state.value.message)
    }

    @Test fun waitingForNetworkMidDownloadKeepsTheEntryQueued() = runTest {
        enqueue("1", "2")
        downloader.outcomes[key("1").id] = ArrayDeque(listOf(DownloadOutcome.WaitingForNetwork))
        val w = worker()
        w.runUntilEmpty()
        assertEquals(listOf("resolve:1", "download:1"), log)
        assertEquals(listOf(key("1"), key("2")), queue.entries().map { it.key })
        assertFalse(queue.entries().any { it.failed })
        assertEquals("esperando wi-fi", w.state.value.message)
    }

    @Test fun tooBigRemovesTheBytesAndFails() = runTest {
        enqueue("1")
        downloader.outcomes[key("1").id] = ArrayDeque(listOf(DownloadOutcome.TooBig))
        val w = worker()
        w.runUntilEmpty()
        assertTrue("remove:${key("1").id}" in log)
        assertTrue(queue.entries().single().failed)
        assertEquals("Frieren ep 1: episodio de más de 3 GB", w.state.value.message)
    }

    @Test fun cancelledDownloadIsNotMarkedFailed() = runTest {
        enqueue("1", "2")
        downloader.outcomes[key("1").id] = ArrayDeque(listOf(DownloadOutcome.Cancelled))
        worker().runUntilEmpty()
        assertTrue(queue.entries().none { it.key == key("1") })
        assertTrue(key("2").id in downloader.completed)
    }

    @Test fun alreadyCompletedEntriesAreDroppedNotDownloaded() = runTest {
        enqueue("1")
        downloader.completed += key("1").id
        worker().runUntilEmpty()
        assertTrue(log.isEmpty())
        assertTrue(queue.entries().isEmpty())
    }

    @Test fun subtitleIsCopiedIntoDownloadsSubsAndRecordedInMeta() = runTest {
        enqueue("1")
        val cached = tmp.newFile("cache-sub.vtt").apply { writeText("WEBVTT\n") }
        backend.episodeReply = { _, _, _ -> Reply.Ok(stream(subtitle = "https://subs.example/a.vtt")) }
        backend.subtitleFileReply = { Reply.Ok(SubtitleFile(cached.path, "text/vtt")) }
        worker().runUntilEmpty()
        val meta = downloader.metas.getValue(key("1").id)
        val path = File(meta.subtitlePath)
        assertEquals(subs.canonicalPath, path.parentFile!!.canonicalPath)
        assertFalse("Frieren" in path.name)
        assertEquals("WEBVTT\n", path.readText())
        assertEquals("text/vtt", meta.subtitleMime)
        assertEquals("en", meta.subtitleLang)
        assertTrue(meta.subtitlesByDefault)
        assertEquals("Frieren", meta.seriesTitle)
    }

    @Test fun subtitleFailureStillDownloadsTheVideo() = runTest {
        enqueue("1")
        backend.episodeReply = { _, _, _ -> Reply.Ok(stream(subtitle = "https://subs.example/a.vtt")) }
        backend.subtitleFileReply = { Reply.Err("404") }
        worker().runUntilEmpty()
        assertEquals("", downloader.metas.getValue(key("1").id).subtitlePath)
        assertTrue(key("1").id in downloader.completed)
    }

    @Test fun stateTracksActiveAndCompleted() = runTest {
        enqueue("1")
        val w = worker()
        w.runUntilEmpty()
        assertEquals(null, w.state.value.active)
        assertEquals(setOf(key("1").id), w.state.value.completed)
        assertFalse(w.state.value.running)
    }
}
