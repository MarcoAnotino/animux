package com.animux.app.ui.home

import com.animux.app.FakeBackend
import com.animux.app.FakeSettings
import com.animux.app.data.Details
import com.animux.app.data.FeedTitle
import com.animux.app.data.HomeFeed
import com.animux.app.data.LatestEpisode
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.Resume
import com.animux.app.ui.ContinuePoint
import com.animux.app.entry
import com.animux.app.historyItem
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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

    private fun feed(title: String) = HomeFeed(
        listOf(LatestEpisode("animeav1:https://animeav1.com/media/$title", title, "1", "", true)),
        listOf(FeedTitle(title, "", "ep 2 · jue")), emptyList(), emptyList(),
    )

    @Test fun localSectionsAppearBeforeTheFeed() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a"))) }
        backend.libraryReply = { Reply.Ok(listOf(entry("a", resume = Resume("2", 10.0, 100.0)))) }
        backend.homeFeedDelayMs = 5_000
        backend.homeFeedReply = { Reply.Ok(feed("x")) }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        runCurrent()
        assertEquals("a", vm.state.value.continueEntry?.id)
        assertEquals(listOf("a"), vm.state.value.history.map { it.id })
        assertFalse(vm.state.value.loading)
        assertEquals(HomeFeed.EMPTY, vm.state.value.feed)
        advanceTimeBy(5_001)
        assertEquals(feed("x"), vm.state.value.feed)
    }

    @Test fun feedFailureLeavesHomeWithoutError() = runTest {
        val backend = FakeBackend()
        backend.homeFeedReply = { Reply.Err("sin red") }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertNull(vm.state.value.error)
        assertEquals(HomeFeed.EMPTY, vm.state.value.feed)
    }

    @Test fun localFailureDoesNotStopTheFeed() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Err("roto") }
        backend.homeFeedReply = { Reply.Ok(feed("x")) }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals("roto", vm.state.value.error)
        assertEquals(feed("x"), vm.state.value.feed)
    }

    @Test fun modeSwitchDuringFeedLoadKeepsNewestMode() = runTest {
        val backend = FakeBackend()
        val settings = FakeSettings()
        backend.homeFeedReply = { m -> if (m == Mode.SUB_ES) Reply.Ok(feed("old")) else Reply.Ok(feed("new")) }
        backend.homeFeedDelayMs = 5_000
        val vm = HomeViewModel(backend, settings, StandardTestDispatcher(testScheduler))
        advanceTimeBy(1_000)
        vm.setMode(Mode.DUB_ES)
        advanceUntilIdle()
        assertEquals(feed("new"), vm.state.value.feed)
        assertEquals(Mode.DUB_ES, backend.homeFeedCalls.last())
    }

    @Test fun modeSwitchClearsTheOldFeedAtOnce() = runTest {
        val backend = FakeBackend()
        val settings = FakeSettings()
        backend.homeFeedReply = { m -> Reply.Ok(feed(m.name)) }
        val vm = HomeViewModel(backend, settings, StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        backend.homeFeedDelayMs = 5_000
        vm.setMode(Mode.SUB_EN)
        runCurrent()
        assertEquals(HomeFeed.EMPTY, vm.state.value.feed)
        advanceUntilIdle()
        assertEquals(feed("SUB_EN"), vm.state.value.feed)
    }

    @Test fun historyShowsThreeRows() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf("a", "b", "c", "d", "e").map { historyItem(it) }) }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals(listOf("a", "b", "c"), vm.state.value.history.map { it.id })
        assertTrue(vm.state.value.hasMoreHistory)
    }

    @Test fun continueCoverComesFromDetails() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a", title = "Re:Monster"))) }
        backend.libraryReply = { Reply.Ok(listOf(entry("a", title = "Re:Monster", resume = Resume("1", 10.0, 100.0)))) }
        backend.detailsReply = { t -> if (t == "Re:Monster") Reply.Ok(Details("https://s4.anilist.co/x.jpg", "", 12)) else Reply.Err("x") }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals("https://s4.anilist.co/x.jpg", vm.state.value.continueCover)
    }

    @Test fun continueCoverIsNullWhenDetailsFail() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a"))) }
        backend.libraryReply = { Reply.Ok(listOf(entry("a", resume = Resume("1", 10.0, 100.0)))) }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertNull(vm.state.value.continueCover)
    }

    @Test fun coverNotFoundIsNotAskedAgainOnEveryVisit() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a"))) }
        backend.libraryReply = { Reply.Ok(listOf(entry("a", resume = Resume("1", 10.0, 100.0)))) }
        backend.detailsReply = { Reply.Ok(Details("", "", 0)) }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        vm.refresh(); advanceUntilIdle()
        vm.refresh(); advanceUntilIdle()
        assertEquals(1, backend.detailsCalls.size)
    }

    @Test fun feedIsAskedBeforeTheCover() = runTest {
        // Both share one Python lane: the lists usually come from the phone's cache, the
        // cover from the network, so the lists go first (measured: 5 s waiting on the cover).
        val backend = FakeBackend()
        backend.historyReply = { Reply.Ok(listOf(historyItem("a", title = "Re:Monster"))) }
        backend.libraryReply = { Reply.Ok(listOf(entry("a", title = "Re:Monster", resume = Resume("1", 10.0, 100.0)))) }
        backend.detailsReply = { Reply.Ok(Details("https://s4.anilist.co/x.jpg", "", 12)) }
        HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals(listOf("homeFeed", "details"), backend.onlineCalls)
    }

    @Test fun savedListsShowAtOnceThenTheFreshOnes() = runTest {
        val old = HomeFeed(emptyList(), listOf(FeedTitle("Old", "", "ep 1")), emptyList(), emptyList(), stale = true)
        val fresh = HomeFeed(emptyList(), listOf(FeedTitle("New", "", "ep 2")), emptyList(), emptyList())
        val backend = FakeBackend()
        backend.homeFeedStaleReply = { Reply.Ok(old) }
        backend.homeFeedReply = { Reply.Ok(fresh) }
        backend.homeFeedDelayMs = 1_000
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceTimeBy(1_500)
        assertEquals("Old", vm.state.value.feed.airing.single().title)
        advanceUntilIdle()
        assertEquals("New", vm.state.value.feed.airing.single().title)
        assertEquals(listOf(true, false), backend.homeFeedAllowStale)
    }

    @Test fun freshSavedListsAreAskedOnce() = runTest {
        val backend = FakeBackend()
        HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertEquals(listOf(true), backend.homeFeedAllowStale)
    }

    @Test fun homeIsReadyOnceLocalSectionsAndListsAreIn() = runTest {
        val backend = FakeBackend()
        backend.homeFeedDelayMs = 1_000
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceTimeBy(500)
        assertFalse(vm.state.value.ready)
        advanceUntilIdle()
        assertTrue(vm.state.value.ready)
    }

    @Test fun homeIsReadyEvenWhenEverythingFails() = runTest {
        val backend = FakeBackend()
        backend.historyReply = { Reply.Err("boom") }
        backend.homeFeedReply = { Reply.Err("offline") }
        val vm = HomeViewModel(backend, FakeSettings(), StandardTestDispatcher(testScheduler))
        advanceUntilIdle()
        assertTrue(vm.state.value.ready)
    }
}
