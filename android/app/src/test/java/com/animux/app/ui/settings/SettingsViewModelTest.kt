package com.animux.app.ui.settings

import com.animux.app.FakeBackend
import com.animux.app.data.BackupCounts
import com.animux.app.data.Reply
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelTest {
    private fun TestScope.vm(b: FakeBackend) = SettingsViewModel(b, StandardTestDispatcher(testScheduler))

    @Test fun exportWritesBackendTextToTheChosenDocument() = runTest {
        val b = FakeBackend().apply { backupExportReply = { Reply.Ok("{\"format\":\"animux-backup\"}") } }
        val vm = vm(b)
        var written: String? = null
        vm.export { written = it }
        advanceUntilIdle()
        assertEquals("{\"format\":\"animux-backup\"}", written)
        assertEquals("biblioteca exportada", vm.state.value.status)
    }

    @Test fun exportFailureWhileWritingIsReported() = runTest {
        val b = FakeBackend().apply { backupExportReply = { Reply.Ok("{}") } }
        val vm = vm(b)
        vm.export { throw java.io.IOException("disk") }
        advanceUntilIdle()
        assertEquals("no se pudo exportar: disk", vm.state.value.status)
    }

    @Test fun importAsksForConfirmationThenReportsCounts() = runTest {
        val b = FakeBackend().apply { backupImportReply = { Reply.Ok(BackupCounts(3, 5)) } }
        val vm = vm(b)
        vm.pickImport("{backup}")
        advanceUntilIdle()
        assertEquals("{backup}", vm.state.value.pendingImport)
        assertTrue(b.calls.none { it.startsWith("backupImport") })
        vm.confirmImport()
        advanceUntilIdle()
        assertEquals(listOf("backupImport:{backup}"), b.calls.filter { it.startsWith("backupImport") })
        assertNull(vm.state.value.pendingImport)
        assertEquals("importado: 3 series · 5 en historial", vm.state.value.status)
    }

    @Test fun cancelImportCallsNothing() = runTest {
        val b = FakeBackend()
        val vm = vm(b)
        vm.pickImport("{backup}")
        vm.cancelImport()
        advanceUntilIdle()
        assertNull(vm.state.value.pendingImport)
        assertTrue(b.calls.none { it.startsWith("backupImport") })
    }

    @Test fun importErrorShowsBackendMessage() = runTest {
        val b = FakeBackend().apply { backupImportReply = { Reply.Err("respaldo inválido: no es JSON") } }
        val vm = vm(b)
        vm.pickImport("x")
        vm.confirmImport()
        advanceUntilIdle()
        assertEquals("no se pudo importar: respaldo inválido: no es JSON", vm.state.value.status)
    }

    @Test fun oversizedFileIsRefusedBeforePython() = runTest {
        val b = FakeBackend()
        val vm = vm(b)
        vm.pickImport("x".repeat(5 * 1024 * 1024 + 1))
        advanceUntilIdle()
        assertNull(vm.state.value.pendingImport)
        assertEquals("archivo demasiado grande", vm.state.value.status)
        assertTrue(b.calls.none { it.startsWith("backupImport") })
    }
}
