package com.animux.app.data.downloads

import com.animux.app.data.Mode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DownloadKeyTest {
    @Test fun roundTripsIdsWithPipesInTheSeriesId() {
        val key = DownloadKey.parse("a|b|SUB_ES|12.5")!!
        assertEquals(DownloadKey("a|b", Mode.SUB_ES, "12.5"), key)
        assertEquals("a|b|SUB_ES|12.5", key.id)
    }

    @Test fun idUsesModeName() {
        assertEquals("animeav1:https://animeav1.com/media/x|DUB_ES|12", DownloadKey("animeav1:https://animeav1.com/media/x", Mode.DUB_ES, "12").id)
    }

    @Test fun rejectsUnknownModeOrMissingParts() {
        assertNull(DownloadKey.parse("x|NOPE|1"))
        assertNull(DownloadKey.parse("x"))
        assertNull(DownloadKey.parse("|SUB_ES|1"))
        assertNull(DownloadKey.parse("x|SUB_ES|"))
    }
}
