package com.animux.app.ui.library

import com.animux.app.FakeBackend
import com.animux.app.data.LibraryEntry
import com.animux.app.data.Reply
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
class LibraryViewModelTest {
    private fun TestScope.vm(b: FakeBackend) = LibraryViewModel(b, StandardTestDispatcher(testScheduler))

    private fun e(id: String, status: String, fav: Boolean = false) = entry(id).copy(status = status, favorite = fav)

    private fun backend(vararg list: LibraryEntry) = FakeBackend().also { b ->
        val store = list.toMutableList()
        b.libraryReply = { Reply.Ok(store.toList()) }
        b.statusReply = { id, st ->
            val i = store.indexOfFirst { it.id == id }
            store[i] = store[i].copy(status = st); Reply.Ok(store[i])
        }
        b.favoriteReply = { id, f ->
            val i = store.indexOfFirst { it.id == id }
            store[i] = store[i].copy(favorite = f); Reply.Ok(store[i])
        }
        b.removeReply = { id -> store.removeAll { it.id == id }; Reply.Ok(Unit) }
    }

    @Test fun blocksNineFilledForThirteenOfTwentyEight() {
        val s = blocks(13, 28)
        assertEquals("█████████░░░░░░░░░░░", s)
        assertEquals(20, s.length)
    }

    @Test fun blocksEdges() {
        assertEquals("░".repeat(20), blocks(0, 12))
        assertEquals("█".repeat(20), blocks(12, 12))
        assertEquals("█".repeat(20), blocks(15, 12))
        assertEquals("██░░", blocks(1, 2, width = 4))
    }

    @Test fun blocksUnknownTotalIsPlainText() {
        assertEquals("1 eps", blocks(1, null))
        assertEquals("3 eps", blocks(3, 0))
    }

    @Test fun countsPartitionOneCallWithFavoritesAsFlag() = runTest {
        val b = backend(e("a", "watching"), e("b", "watching", true), e("c", "watch_later"), e("d", "dropped"))
        var reads = 0
        val inner = b.libraryReply; b.libraryReply = { reads++; inner() }
        val vm = vm(b); advanceUntilIdle()
        val s = vm.state.value
        assertEquals(1, reads)
        assertEquals(2, s.counts[LibraryTab.VIENDO]); assertEquals(1, s.counts[LibraryTab.VER_DESPUES])
        assertEquals(0, s.counts[LibraryTab.COMPLETADO]); assertEquals(1, s.counts[LibraryTab.FAVORITOS])
        assertEquals(1, s.counts[LibraryTab.ABANDONADO])
        assertEquals(listOf("a", "b"), s.visible.map { it.id })
        vm.selectTab(LibraryTab.FAVORITOS)
        assertEquals(listOf("b"), vm.state.value.visible.map { it.id })
    }

    @Test fun movingChangesCountsAndClosesSheet() = runTest {
        val vm = vm(backend(e("a", "watching"), e("b", "watching")))
        advanceUntilIdle()
        vm.openSheet("a"); assertEquals("a", vm.state.value.sheetEntry?.id)
        vm.move("completed"); advanceUntilIdle()
        val s = vm.state.value
        assertEquals(1, s.counts[LibraryTab.VIENDO]); assertEquals(1, s.counts[LibraryTab.COMPLETADO])
        assertNull(s.sheetId)
    }

    @Test fun failedMoveKeepsRowAndShowsError() = runTest {
        val b = backend(e("a", "watching"))
        b.statusReply = { _, _ -> Reply.Err("boom") }
        val vm = vm(b); advanceUntilIdle()
        vm.openSheet("a"); vm.move("dropped"); advanceUntilIdle()
        val s = vm.state.value
        assertEquals(1, s.counts[LibraryTab.VIENDO]); assertEquals("boom", s.actionError)
    }

    @Test fun toggleFavoriteUpdatesFavoritesCount() = runTest {
        val vm = vm(backend(e("a", "watching"))); advanceUntilIdle()
        vm.openSheet("a"); vm.toggleFavorite(); advanceUntilIdle()
        assertEquals(1, vm.state.value.counts[LibraryTab.FAVORITOS])
        vm.openSheet("a"); vm.toggleFavorite(); advanceUntilIdle()
        assertEquals(0, vm.state.value.counts[LibraryTab.FAVORITOS])
    }

    @Test fun removeNeedsSecondTap() = runTest {
        val b = backend(e("a", "watching"))
        val vm = vm(b); advanceUntilIdle()
        vm.openSheet("a")
        vm.remove(); advanceUntilIdle()
        assertTrue(vm.state.value.confirmDelete)
        assertFalse(b.calls.any { it.startsWith("remove") })
        assertEquals(1, vm.state.value.visible.size)
        vm.remove(); advanceUntilIdle()
        assertEquals(listOf("remove:a"), b.calls.filter { it.startsWith("remove") })
        assertTrue(vm.state.value.visible.isEmpty()); assertNull(vm.state.value.sheetId)
        assertFalse(vm.state.value.confirmDelete)
    }

    @Test fun closingSheetDisarmsConfirmation() = runTest {
        val vm = vm(backend(e("a", "watching"))); advanceUntilIdle()
        vm.openSheet("a"); vm.remove(); vm.closeSheet()
        vm.openSheet("a")
        assertFalse(vm.state.value.confirmDelete)
    }

    @Test fun failedRemoveKeepsRow() = runTest {
        val b = backend(e("a", "watching"))
        b.removeReply = { Reply.Err("nope") }
        val vm = vm(b); advanceUntilIdle()
        vm.openSheet("a"); vm.remove(); vm.remove(); advanceUntilIdle()
        assertEquals(1, vm.state.value.visible.size); assertEquals("nope", vm.state.value.actionError)
    }

    @Test fun emptyStatePerTab() {
        val texts = LibraryTab.entries.map { it.empty }
        assertTrue(texts.all { it.isNotBlank() })
        assertEquals(texts.size, texts.toSet().size)
    }

    @Test fun failedRefreshKeepsPreviousDataAndReportsError() = runTest {
        val b = backend(e("a", "watching"))
        val vm = vm(b); advanceUntilIdle()
        b.libraryReply = { Reply.Err("sin conexión") }
        vm.refresh(); advanceUntilIdle()
        assertEquals(1, vm.state.value.visible.size); assertEquals("sin conexión", vm.state.value.error)
        assertFalse(vm.state.value.loading)
    }

    @Test fun initialLoadError() = runTest {
        val b = FakeBackend().also { it.libraryReply = { Reply.Err("x") } }
        val vm = vm(b); advanceUntilIdle()
        assertNotNull(vm.state.value.error); assertTrue(vm.state.value.entries.isEmpty())
    }
}
