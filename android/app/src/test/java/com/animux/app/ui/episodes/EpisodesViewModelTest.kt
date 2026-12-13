package com.animux.app.ui.episodes

import com.animux.app.FakeBackend
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Resume
import com.animux.app.data.ServerOption
import com.animux.app.data.SourceOption
import com.animux.app.entry
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class EpisodesViewModelTest {
    private fun TestScope.vm(backend: FakeBackend) =
        EpisodesViewModel(backend, "a1", "Frieren", Mode.SUB_ES, StandardTestDispatcher(testScheduler))

    @Test fun cellsClassifyWatchedPartialNewIncludingDecimals() {
        val e = entry("a1", watched = listOf("1", "12.5")).copy(progress = mapOf("2" to 30.0, "1" to 5.0))
        val cells = cells(listOf("1", "2", "3", "12.5"), e)
        assertEquals(
            listOf(CellState.WATCHED, CellState.PARTIAL, CellState.NEW, CellState.WATCHED),
            cells.map { it.state },
        )
        assertEquals(listOf("1", "2", "3", "12.5"), cells.map { it.number })
    }

    @Test fun cellsEmptyAndNullEntry() {
        assertTrue(cells(emptyList(), null).isEmpty())
        assertEquals(listOf(CellState.NEW), cells(listOf("1"), null).map { it.state })
    }

    @Test fun cdnLineFormats() {
        assertEquals("● cdn 1.4 MB/s · 5× más rápido que el video", cdnLine(1_400_000.0, 5.0))
        assertEquals("● cdn sin medir", cdnLine(0.0, 0.0))
        assertEquals("● cdn sin medir", cdnLine(1_400_000.0, 0.0))
    }

    @Test fun seguirTargetIsResumeElseFirstNew() {
        val c = cells(listOf("1", "2", "3"), entry("a1", watched = listOf("1")))
        assertEquals("2", seguirTarget(c, entry("a1", watched = listOf("1"))))
        val r = entry("a1", resume = Resume("3", 842.0, 1400.0))
        assertEquals("3", seguirTarget(c, r))
        assertNull(seguirTarget(emptyList(), null))
    }

    @Test fun seguirSkipsAFinishedResumeAndShowsNoTime() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "3")) }
        // Quit during ep 2's credits: resume still names ep 2 at 95 %.
        b.libraryReply = { Reply.Ok(listOf(entry("a1", resume = Resume("2", 1330.0, 1400.0), watched = listOf("1", "2")))) }
        val vm = vm(b); advanceUntilIdle()
        assertEquals("3", vm.state.value.seguir)
        assertNull(vm.state.value.seguirResume)
    }

    @Test fun seguirKeepsAnUnfinishedResumeAndItsTime() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "3")) }
        val r = Resume("2", 842.0, 1400.0)
        b.libraryReply = { Reply.Ok(listOf(entry("a1", resume = r, watched = listOf("1")))) }
        val vm = vm(b); advanceUntilIdle()
        assertEquals("2", vm.state.value.seguir)
        assertEquals(r, vm.state.value.seguirResume)
    }

    @Test fun loadsEpisodesAndEntry() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2", "12.5")) }
        b.libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1")))) }
        val vm = vm(b); advanceUntilIdle()
        val s = vm.state.value
        assertEquals(listOf("1", "2", "12.5"), s.episodes.map { it.number })
        assertEquals(CellState.WATCHED, s.episodes[0].state)
        assertFalse(s.loading); assertNull(s.error)
        assertEquals("● cdn sin medir", s.cdnLine)
    }

    @Test fun episodesFailureShowsErrorAndRetryRecovers() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Err("sin red") }
        val vm = vm(b); advanceUntilIdle()
        assertEquals("sin red", vm.state.value.error)
        assertFalse(vm.state.value.loading)
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        vm.retry(); advanceUntilIdle()
        assertNull(vm.state.value.error)
        assertEquals(1, vm.state.value.episodes.size)
    }

    @Test fun watchLaterUpsertsFirstWhenNotInLibrary() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        val vm = vm(b); advanceUntilIdle()
        vm.watchLater(); advanceUntilIdle()
        assertEquals(listOf("upsert:a1:2", "status:watch_later"), b.calls)
        assertEquals("watch_later", vm.state.value.entry?.status)
    }

    @Test fun upsertSendsLastEpisodeNumberNotCount() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok((1..12).map { it.toString() } + listOf("12.5", "13")) }
        val vm = vm(b); advanceUntilIdle()
        vm.watchLater(); advanceUntilIdle()
        assertEquals("upsert:a1:13", b.calls.first())
    }

    @Test fun watchLaterSkipsUpsertWhenInLibrary() = runTest {
        val b = FakeBackend()
        b.libraryReply = { Reply.Ok(listOf(entry("a1"))) }
        val vm = vm(b); advanceUntilIdle()
        vm.watchLater(); advanceUntilIdle()
        assertEquals(listOf("status:watch_later"), b.calls)
    }

    @Test fun favoriteToggles() = runTest {
        val b = FakeBackend()
        val vm = vm(b); advanceUntilIdle()
        vm.toggleFavorite(); advanceUntilIdle()
        assertEquals(listOf("upsert:a1:null", "favorite:true"), b.calls)
        assertTrue(vm.state.value.entry!!.favorite)
        vm.toggleFavorite(); advanceUntilIdle()
        assertEquals("favorite:false", b.calls.last())
        assertFalse(vm.state.value.entry!!.favorite)
    }

    @Test fun actionFailureKeepsStateAndReports() = runTest {
        val b = FakeBackend()
        b.upsertReply = { _, _, _, _ -> Reply.Err("disco lleno") }
        val vm = vm(b); advanceUntilIdle()
        vm.toggleFavorite(); advanceUntilIdle()
        assertNull(vm.state.value.entry)
        assertEquals("disco lleno", vm.state.value.actionError)
    }

    @Test fun sourcesLoadLazilyOnceAndSelectingResetsServer() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        b.sourcesReply = { Reply.Ok(listOf(SourceOption("jkanime", "jkanime", "ok", ""))) }
        val vm = vm(b); advanceUntilIdle()
        assertTrue(b.calls.isEmpty())
        vm.openSources(); advanceUntilIdle()
        vm.openSources(); advanceUntilIdle()
        assertEquals(listOf("sources:1"), b.calls)
        assertEquals("jkanime", vm.state.value.sources?.single()?.sourceId)
        vm.selectServer("c9", "1080p")
        vm.selectSource("jkanime", "jkanime")
        assertEquals("jkanime", vm.state.value.selectedSource)
        assertEquals("auto", vm.state.value.selectedServer)
    }

    @Test fun selectingSourceInvalidatesServers() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        b.serversReply = { _, src -> Reply.Ok(listOf(ServerOption("c-$src", "HLS", "1080p", "ok"))) }
        val vm = vm(b); advanceUntilIdle()
        vm.openServers(); advanceUntilIdle()
        assertEquals("c-auto", vm.state.value.servers?.single()?.candidateId)
        vm.selectSource("x", "x")
        assertNull(vm.state.value.servers)
        vm.openServers(); advanceUntilIdle()
        assertEquals("c-x", vm.state.value.servers?.single()?.candidateId)
    }

    @Test fun dropdownFailureShowsErrorAndRetries() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        b.sourcesReply = { Reply.Err("timeout") }
        val vm = vm(b); advanceUntilIdle()
        vm.openSources(); advanceUntilIdle()
        assertEquals("timeout", vm.state.value.sourcesError)
        assertNull(vm.state.value.sources)
        b.sourcesReply = { Reply.Ok(emptyList()) }
        vm.openSources(); advanceUntilIdle()
        assertNull(vm.state.value.sourcesError)
        assertNotNull(vm.state.value.sources)
    }

    @Test fun refreshReloadsEntryAfterPlayback() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        val vm = vm(b); advanceUntilIdle()
        assertEquals(CellState.NEW, vm.state.value.episodes[0].state)
        b.libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1")))) }
        vm.refresh(); advanceUntilIdle()
        assertEquals(CellState.WATCHED, vm.state.value.episodes[0].state)
    }

    @Test fun cellsDropDuplicateNumbersKeepingFirst() {
        val e = entry("a1", watched = listOf("2"))
        assertEquals(listOf("1", "2", "3"), cells(listOf("1", "2", "1", "3", "2"), e).map { it.number })
    }

    @Test fun serverLabelsNumberDuplicatesAndAppendQuality() {
        val s = listOf(
            ServerOption("a", "JKPlayer", "", "ok"), ServerOption("b", "JKPlayer", "1080p", "ok"),
            ServerOption("c", "Okru", "", "ok"), ServerOption("d", "JKPlayer", "", "ok"),
        )
        assertEquals(listOf("JKPlayer 1", "JKPlayer 2 · 1080p", "Okru", "JKPlayer 3"), serverLabels(s))
        assertEquals(listOf("Okru · 720p"), serverLabels(listOf(ServerOption("c", "Okru", "720p", "ok"))))
    }

    @Test fun doubleTapFavoriteTogglesTwiceAndUpsertsOnce() = runTest {
        val b = FakeBackend()
        b.actionDelayMs = 50
        val vm = vm(b); advanceUntilIdle()
        vm.toggleFavorite(); vm.toggleFavorite(); advanceUntilIdle()
        assertEquals(listOf("upsert:a1:null", "favorite:true", "favorite:false"), b.calls)
        assertFalse(vm.state.value.entry!!.favorite)
    }

    @Test fun failedLibraryReadKeepsPreviousEntryAndReports() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1", "2")) }
        b.libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1")))) }
        val vm = vm(b); advanceUntilIdle()
        b.libraryReply = { Reply.Err("sin biblioteca") }
        vm.refresh(); advanceUntilIdle()
        assertEquals(CellState.WATCHED, vm.state.value.episodes[0].state)
        assertNotNull(vm.state.value.entry)
        assertEquals("sin biblioteca", vm.state.value.libraryError)
        b.libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1", "2")))) }
        vm.refresh(); advanceUntilIdle()
        assertNull(vm.state.value.libraryError)
        assertEquals(CellState.WATCHED, vm.state.value.episodes[1].state)
    }

    @Test fun retryAfterFailedLibraryReadKeepsEntry() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        b.libraryReply = { Reply.Ok(listOf(entry("a1", watched = listOf("1")))) }
        val vm = vm(b); advanceUntilIdle()
        b.libraryReply = { Reply.Err("x") }
        vm.retry(); advanceUntilIdle()
        assertEquals(CellState.WATCHED, vm.state.value.episodes[0].state)
    }

    @Test fun staleServersOkIsDiscardedAfterSourceChange() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        b.serversReply = { _, src -> Reply.Ok(listOf(ServerOption("c-$src", "HLS", "", "ok"))) }
        val vm = vm(b); advanceUntilIdle()
        vm.openServers()          // request for "auto" in flight
        vm.selectSource("x", "x") // source changes before it lands
        advanceUntilIdle()
        assertNull(vm.state.value.servers)
        assertFalse(vm.state.value.serversLoading)
    }

    @Test fun staleServersErrIsDiscardedAfterSourceChange() = runTest {
        val b = FakeBackend()
        b.episodesReply = { _, _, _ -> Reply.Ok(listOf("1")) }
        b.serversReply = { _, _ -> Reply.Err("viejo") }
        val vm = vm(b); advanceUntilIdle()
        vm.openServers()
        vm.selectSource("x", "x")
        advanceUntilIdle()
        assertNull(vm.state.value.serversError)
        assertNull(vm.state.value.servers)
    }
}
