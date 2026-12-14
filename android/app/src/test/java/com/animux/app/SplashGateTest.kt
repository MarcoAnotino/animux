package com.animux.app

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SplashGateTest {
    @Test fun keepsTheSplashUntilInicioIsReady() {
        var now = 0L
        val gate = SplashGate(maxWaitMs = 4_000, now = { now })
        now = 1_000
        assertTrue(gate.keep())
        gate.release()
        assertFalse(gate.keep())
    }

    @Test fun neverKeepsItLongerThanTheMaximum() {
        var now = 0L
        val gate = SplashGate(maxWaitMs = 4_000, now = { now })
        now = 3_999
        assertTrue(gate.keep())
        now = 4_000
        assertFalse(gate.keep())
    }
}
