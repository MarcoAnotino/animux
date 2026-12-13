package com.animux.app.ui.search

import com.animux.app.FakeBackend
import com.animux.app.FakeSettings
import com.animux.app.data.Details
import com.animux.app.data.Mode
import com.animux.app.data.Reply
import com.animux.app.data.SearchItem
import com.animux.app.entry
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SearchViewModelTest {
    private val items = listOf(
        SearchItem("1", "Sousou no Frieren", 28, "jkanime"),
        SearchItem("2", "Sousou no Frieren 2nd Season", 10, "jkanime"),
    )

    private fun TestScope.vm(backend: FakeBackend, settings: FakeSettings = FakeSettings()) =
        SearchViewModel(backend, settings, StandardTestDispatcher(testScheduler))

    @Test fun debounceIssuesOneCallForQuickTyping() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) } }
        val vm = vm(backend)
        advanceUntilIdle()
        vm.onQuery("f"); advanceTimeBy(100)
        vm.onQuery("fr"); advanceTimeBy(100)
        vm.onQuery("fri"); advanceTimeBy(349)
        assertEquals(0, backend.searchCalls.size)
        advanceTimeBy(2); advanceUntilIdle()
        assertEquals(listOf("fri" to Mode.SUB_ES), backend.searchCalls)
        assertEquals(items, vm.state.value.results)
        assertEquals(0, vm.state.value.selected)
    }

    @Test fun statusLineNamesWhatIsHappening() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) }; searchDelayMs = 200 }
        val vm = vm(backend)
        vm.onQuery("fri")
        advanceTimeBy(351)
        assertEquals("$ buscar · sub es · probando…", vm.state.value.status)
        advanceUntilIdle()
        assertEquals("$ buscar · sub es", vm.state.value.status)
    }

    @Test fun errorReplySetsErrorAndRetryWorks() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Err("jkanime no respondió") } }
        val vm = vm(backend)
        vm.onQuery("fri"); advanceTimeBy(400); advanceUntilIdle()
        assertEquals("jkanime no respondió", vm.state.value.error)
        assertTrue(vm.state.value.results.isEmpty())

        backend.searchReply = { _, _ -> Reply.Ok(items) }
        vm.retry(); advanceUntilIdle()
        assertNull(vm.state.value.error)
        assertEquals(2, vm.state.value.results.size)
        assertEquals(2, backend.searchCalls.size)
    }

    @Test fun modeChangeRerunsTheQueryAndPersists() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) } }
        val settings = FakeSettings()
        val vm = vm(backend, settings)
        vm.onQuery("frieren"); advanceTimeBy(400); advanceUntilIdle()
        vm.setMode(Mode.DUB_ES); advanceUntilIdle()
        assertEquals(listOf("frieren" to Mode.SUB_ES, "frieren" to Mode.DUB_ES), backend.searchCalls)
        assertEquals(Mode.DUB_ES, settings.mode.value)
        assertEquals(Mode.DUB_ES, vm.state.value.mode)
    }

    @Test fun modeChangedElsewhereAlsoRerunsAndEmptyQueryDoesNot() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) } }
        val settings = FakeSettings()
        val vm = vm(backend, settings)
        advanceUntilIdle()
        settings.setMode(Mode.SUB_EN); advanceUntilIdle()
        assertEquals(0, backend.searchCalls.size)
        assertEquals(Mode.SUB_EN, vm.state.value.mode)
        vm.onQuery("x"); advanceTimeBy(400); advanceUntilIdle()
        settings.setMode(Mode.DUB_EN); advanceUntilIdle()
        assertEquals(2, backend.searchCalls.size)
    }

    @Test fun selectionLoadsDetailsAndLibraryProgress() = runTest {
        val backend = FakeBackend().apply {
            searchReply = { _, _ -> Reply.Ok(items) }
            detailsReply = { Reply.Ok(Details("http://cover/$it", "sinopsis de $it", 28)) }
            libraryReply = { Reply.Ok(listOf(entry("2", last = "13"))) }
        }
        val vm = vm(backend)
        vm.onQuery("frieren"); advanceTimeBy(400); advanceUntilIdle()
        assertEquals("sinopsis de Sousou no Frieren", vm.state.value.details?.synopsis)
        assertNull(vm.state.value.watchedUpTo)

        vm.select(1); advanceUntilIdle()
        assertEquals(1, vm.state.value.selected)
        assertEquals("http://cover/Sousou no Frieren 2nd Season", vm.state.value.details?.coverUrl)
        assertEquals("13", vm.state.value.watchedUpTo)
    }

    @Test fun recentsAreCommittedDeduplicatedAndCapped() = runTest {
        val settings = FakeSettings()
        val vm = vm(FakeBackend(), settings)
        vm.onQuery("Frieren"); vm.commitRecent()
        vm.onQuery("frieren"); vm.commitRecent()
        assertEquals(listOf("frieren"), settings.recents.value)
        for (i in 1..10) { vm.onQuery("q$i"); vm.commitRecent() }
        assertEquals(8, settings.recents.value.size)
        assertEquals("q10", settings.recents.value.first())
        advanceUntilIdle()
        assertNotNull(vm.state.value.recents.firstOrNull())
    }

    @Test fun blankQueryClearsResultsWithoutCalling() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) } }
        val vm = vm(backend)
        vm.onQuery("fri"); advanceTimeBy(400); advanceUntilIdle()
        vm.onQuery(""); advanceTimeBy(400); advanceUntilIdle()
        assertTrue(vm.state.value.results.isEmpty())
        assertEquals(1, backend.searchCalls.size)
    }

    @Test fun emptyResultIsNotReportedBeforeDebouncedSearchCompletes() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(emptyList()) }; searchDelayMs = 200 }
        val vm = vm(backend)
        vm.onQuery("zzz")
        assertTrue(vm.state.value.searching)          // debounce window counts as searching
        assertTrue(!vm.state.value.searched)
        advanceTimeBy(351)                           // search in flight
        assertTrue(vm.state.value.searching && !vm.state.value.searched)
        advanceUntilIdle()
        assertTrue(!vm.state.value.searching && vm.state.value.searched)
        assertTrue(vm.state.value.results.isEmpty())
        vm.onQuery("zzzz")
        assertTrue(vm.state.value.searching && !vm.state.value.searched)
    }

    @Test fun detailsFailureSetsPreviewFailedAndRetryRecovers() = runTest {
        val backend = FakeBackend().apply {
            searchReply = { _, _ -> Reply.Ok(items) }
            detailsReply = { Reply.Err("anilist no respondió") }
        }
        val vm = vm(backend)
        vm.onQuery("frieren"); advanceTimeBy(400); advanceUntilIdle()
        assertEquals(PreviewStatus.FAILED, vm.state.value.preview)
        assertEquals("anilist no respondió", vm.state.value.previewError)
        assertNull(vm.state.value.details)

        backend.detailsReply = { Reply.Ok(Details("c", "sinopsis", 28)) }
        vm.retryPreview(); advanceUntilIdle()
        assertEquals(PreviewStatus.LOADED, vm.state.value.preview)
        assertNull(vm.state.value.previewError)
        assertEquals("sinopsis", vm.state.value.details?.synopsis)
    }

    @Test fun previewIsLoadingWhileDetailsPending() = runTest {
        val backend = FakeBackend().apply { searchReply = { _, _ -> Reply.Ok(items) }; detailsDelayMs = 500 }
        val vm = vm(backend)
        vm.onQuery("frieren"); advanceTimeBy(351)
        assertEquals(PreviewStatus.LOADING, vm.state.value.preview)
    }

    @Test fun presearchRunsOnceAndSkipsBlank() = runTest {
        val backend = FakeBackend()
        val vm = vm(backend)
        vm.presearch("")
        vm.presearch("   ")
        advanceUntilIdle()
        assertEquals(0, backend.searchCalls.size)
        vm.presearch("Kyoufu Collector")
        advanceUntilIdle()
        vm.presearch("Kyoufu Collector")
        advanceUntilIdle()
        assertEquals(listOf("Kyoufu Collector"), backend.searchCalls.map { it.first })
        assertEquals("Kyoufu Collector", vm.state.value.query)
    }
}
