package com.animux.app.data

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.fail
import org.junit.Test

class PythonCallTest {
    @Test fun cancellationIsRethrownNotTurnedIntoErr() = runTest {
        val dispatcher = StandardTestDispatcher(testScheduler)
        try {
            val reply = pythonCall(dispatcher, Json::unit) { throw CancellationException("cancelled") }
            fail("CancellationException was swallowed into $reply")
        } catch (e: CancellationException) {
            assertEquals("cancelled", e.message)
        }
    }

    @Test fun otherFailuresBecomeErr() = runTest {
        val dispatcher = StandardTestDispatcher(testScheduler)
        assertEquals(Reply.Err("boom"), pythonCall(dispatcher, Json::unit) { throw IllegalStateException("boom") })
        assertEquals(Reply.Ok(Unit), pythonCall(dispatcher, Json::unit) { """{"ok": true}""" })
    }
}
