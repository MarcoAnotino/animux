package com.animux.app.ui.library

import com.animux.app.FakeBackend
import com.animux.app.FakeDownloads
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.downloads.DownloadKey
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class LibraryDownloadsTest {
    private val downloads = FakeDownloads()
    private val backend = FakeBackend().apply { libraryReply = { Reply.Err("sin conexión") } }

    private fun TestScope.vm() = LibraryViewModel(backend, StandardTestDispatcher(testScheduler), downloads)

    @Test fun descargasTabGroupsCompletedBySeriesWithoutNetwork() = runTest {
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "2"), bytes = 200_000_000)
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "10"), bytes = 300_000_000)
        downloads.finish(DownloadKey("a1", Mode.DUB_ES, "1"), bytes = 100_000_000)
        downloads.finish(DownloadKey("b2", Mode.SUB_EN, "1"), title = "Re:Monster", bytes = 50_000_000)
        val vm = vm(); advanceUntilIdle()
        vm.selectTab(LibraryTab.DESCARGAS)
        val groups = vm.state.value.downloadGroups
        assertEquals(listOf("Frieren" to Mode.SUB_ES, "Frieren" to Mode.DUB_ES, "Re:Monster" to Mode.SUB_EN), groups.map { it.title to it.mode })
        assertEquals(listOf("2", "10"), groups[0].episodes)
        assertEquals(500_000_000L, groups[0].bytes)
        assertEquals(4, vm.state.value.counts[LibraryTab.DESCARGAS])
    }

    @Test fun groupsFollowDownloadState() = runTest {
        val vm = vm(); advanceUntilIdle()
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "1"))
        advanceUntilIdle()
        assertEquals(1, vm.state.value.downloadGroups.size)
    }

    @Test fun deleteSeriesCancelsActiveAndRemovesAll() = runTest {
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "1"))
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "2"))
        downloads.finish(DownloadKey("a1", Mode.DUB_ES, "1"))
        val vm = vm(); advanceUntilIdle()
        vm.deleteDownloadedSeries("a1", Mode.SUB_ES)
        assertEquals(
            listOf("cancelSeries:a1:SUB_ES", "delete:a1|SUB_ES|1,a1|SUB_ES|2"),
            downloads.calls,
        )
    }

    @Test fun deleteEpisodeRemovesOnlyThatId() = runTest {
        downloads.finish(DownloadKey("a1", Mode.SUB_ES, "1"))
        val vm = vm(); advanceUntilIdle()
        vm.deleteDownloadedEpisode(DownloadKey("a1", Mode.SUB_ES, "1").id)
        assertEquals(listOf("delete:a1|SUB_ES|1"), downloads.calls)
    }
}
