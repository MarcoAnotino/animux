package com.animux.app.data.downloads

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DownloadRulesTest {
    @Test fun pickVideoHeightRespectsTheCap() {
        assertEquals(720, DownloadRules.pickVideoHeight(listOf(360, 720, 1080), hd = false))
        assertEquals(1080, DownloadRules.pickVideoHeight(listOf(360, 720, 1080), hd = true))
        assertEquals(1080, DownloadRules.pickVideoHeight(listOf(1080), hd = false))
        assertEquals(480, DownloadRules.pickVideoHeight(listOf(1080, 480, 2160), hd = false))
        assertEquals(1080, DownloadRules.pickVideoHeight(listOf(2160, 1080), hd = true))
        assertNull(DownloadRules.pickVideoHeight(emptyList(), false))
    }

    @Test fun canStartNeedsOneGigabyteFree() {
        assertFalse(DownloadRules.canStart(999_999_999))
        assertTrue(DownloadRules.canStart(1_000_000_000))
    }
}
