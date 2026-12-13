package com.animux.app.ui.episodes

import com.animux.app.FakeBackend
import com.animux.app.FakeDownloads
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.downloads.DownloadKey
import com.animux.app.entry
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class EpisodesDownloadsTest {
    private val downloads = FakeDownloads()
    private val backend = FakeBackend().apply {
        episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "3", "12.5")) }
        libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1", "3")))) }
    }

    private fun TestScope.vm() =
        EpisodesViewModel(backend, "a1", "Frieren", Mode.SUB_ES, StandardTestDispatcher(testScheduler), downloads)

    private fun key(ep: String) = DownloadKey("a1", Mode.SUB_ES, ep)

    @Test fun downloadAllEnqueuesEveryEpisodeInTheCurrentMode() = runTest {
        val vm = vm(); advanceUntilIdle()
        vm.downloadAll(); advanceUntilIdle()
        val (keys, titles) = downloads.enqueued.single()
        assertEquals(listOf("1", "2", "3", "12.5").map(::key), keys)
        assertEquals(mapOf("a1" to "Frieren"), titles)
        assertEquals("4 episodios en cola", vm.state.value.downloadStatus)
    }

    @Test fun downloadUnwatchedSkipsWatchedEpisodes() = runTest {
        val vm = vm(); advanceUntilIdle()
        vm.downloadUnwatched(); advanceUntilIdle()
        assertEquals(listOf("2", "12.5").map(::key), downloads.enqueued.single().first)
    }

    @Test fun downloadOneEnqueuesThatEpisode() = runTest {
        val vm = vm(); advanceUntilIdle()
        vm.download("3"); advanceUntilIdle()
        assertEquals(listOf(key("3")), downloads.enqueued.single().first)
    }

    @Test fun cellStateReflectsQueueActiveAndCompleted() = runTest {
        val vm = vm(); advanceUntilIdle()
        downloads.enqueue(listOf(key("1"), key("2"), key("3")), mapOf("a1" to "Frieren"))
        downloads.activate(key("2"), 37.4f)
        downloads.finish(key("12.5"))
        downloads.state.value = downloads.state.value.copy(
            queued = downloads.state.value.queued.map { if (it.key == key("3")) it.copy(failed = true) else it },
        )
        advanceUntilIdle()
        val badges = vm.state.value.downloads
        assertEquals(DownloadBadge(DownloadMark.QUEUED), badges["1"])
        assertEquals(DownloadBadge(DownloadMark.ACTIVE, 37), badges["2"])
        assertEquals(DownloadBadge(DownloadMark.FAILED), badges["3"])
        assertEquals(DownloadBadge(DownloadMark.DONE), badges["12.5"])
    }

    @Test fun otherModesDoNotMarkCells() = runTest {
        val vm = vm(); advanceUntilIdle()
        downloads.finish(DownloadKey("a1", Mode.DUB_ES, "1"))
        downloads.finish(DownloadKey("other", Mode.SUB_ES, "2"))
        advanceUntilIdle()
        assertNull(vm.state.value.downloads["1"])
        assertNull(vm.state.value.downloads["2"])
    }

    @Test fun deleteDownloadCallsGatewayWithThatId() = runTest {
        val vm = vm(); advanceUntilIdle()
        vm.deleteDownload("2")
        assertEquals(listOf("delete:${key("2").id}"), downloads.calls)
    }

    @Test fun retryDownloadCallsGatewayWithThatId() = runTest {
        val vm = vm(); advanceUntilIdle()
        vm.retryDownload("2")
        assertEquals(listOf("retry:${key("2").id}"), downloads.calls)
    }
}
