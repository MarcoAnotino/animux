package com.animux.app.ui.home

import com.animux.app.FakeBackend
import com.animux.app.FakeSettings
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Resume
import com.animux.app.ui.ContinuePoint
import com.animux.app.entry
import com.animux.app.historyItem
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class HomeViewModelTest {
    @Test fun emptyLibraryShowsNoContinueCard() = runTest {
        val vm = HomeViewModel(FakeBackend(), FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertNull(vm.state.value.continueEntry)
        assertTrue(vm.state.value.history.isEmpty())
        assertNull(vm.state.value.error)
    }

    @Test fun picksNewestResume() = runTest {
        val backend = FakeBackend()
        // history() is ordered newest first by the facade
        backend.historyReply = { Reply.Ok(listOf(historyItem("b"), historyItem("a"), historyItem("c"))) }
        backend.libraryReply = {
            Reply.Ok(listOf(
                entry("a", resume = Resume("3", 10.0, 100.0)),
                entry("b"), // newest but nothing to resume
                entry("c", resume = Resume("5", 20.0, 100.0)),
            ))
        }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals("a", vm.state.value.continueEntry?.id)
        assertEquals(listOf("b", "a", "c"), vm.state.value.history.map { it.id })
    }

    @Test fun finishedResumePointsTheCardAtTheNextEpisodeWithoutTime() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a"), historyItem("b"))) }
        backend.libraryReply = {
            Reply.Ok(listOf(
                entry("a", resume = Resume("5", 1330.0, 1400.0), total = 12), // credits of ep 5
                entry("b", resume = Resume("12", 1400.0, 1400.0), watched = listOf("12"), total = 12),
            ))
        }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals("a", vm.state.value.continueEntry?.id)
        assertEquals(ContinuePoint("6", null), vm.state.value.continuePoint)

        backend.historyReply = { Reply.Ok(listOf(historyItem("b"))) }
        vm.refresh(); advanceUntilIdle()
        // Last episode finished: the next number is not knowable, so the card shows the show, no time.
        assertEquals(ContinuePoint(null, null), vm.state.value.continuePoint)
    }

    @Test fun historyRowsCarryProgressAndCompletion() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a"), historyItem("b"))) }
        backend.libraryReply = {
            Reply.Ok(listOf(
                entry("a", watched = listOf("1", "2"), total = 2),
                entry("b", watched = listOf("1"), total = 13),
            ))
        }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        val (a, b) = vm.state.value.history
        assertTrue(a.complete); assertEquals(2, a.watched); assertEquals(2, a.total)
        assertTrue(!b.complete)
    }

    @Test fun modeChipPersists() = runTest {
        val settings = FakeSettings()
        val vm = HomeViewModel(FakeBackend(), settings, StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        vm.setMode(Mode.DUB_ES)
        advanceUntilIdle()
        assertEquals(Mode.DUB_ES, settings.mode.value)
        assertEquals(Mode.DUB_ES, vm.state.value.mode)
    }

    @Test fun backendErrorSetsRetryableError() = runTest {
        val backend = FakeBackend()
        backend.libraryReply = { Reply.Err("boom") }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals("boom", vm.state.value.error)
        backend.libraryReply = { Reply.Ok(emptyList()) }
        vm.refresh()
        advanceUntilIdle()
        assertNull(vm.state.value.error)
    }
}
