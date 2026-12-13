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

    @Test fun canContinueKeepsAFloorWhileDownloading() {
        assertFalse(DownloadRules.canContinue(299_999_999))
        assertTrue(DownloadRules.canContinue(300_000_000))
    }

    /** A new resolve gives a new URL: the unfinished bytes of the old one are removed, never merged. */
    @Test fun mustReplaceAnUnfinishedDownloadFromAnotherUrl() {
        assertFalse(DownloadRules.mustReplace(existingUri = null, existingCompleted = false, newUri = "https://a/1"))
        assertTrue(DownloadRules.mustReplace("https://a/1", false, "https://a/2"))
        assertFalse(DownloadRules.mustReplace("https://a/1", false, "https://a/1"))
        assertFalse(DownloadRules.mustReplace("https://a/1", true, "https://a/2"))
    }

    /** A stream whose video the phone cannot decode (e.g. 10-bit H.264) is not worth downloading. */
    @Test fun videoIsUnsupportedOnlyWhenNoVideoTrackCanPlay() {
        assertTrue(DownloadRules.videoUnsupported(videoTracks = 1, supportedVideoTracks = 0))
        assertFalse(DownloadRules.videoUnsupported(videoTracks = 3, supportedVideoTracks = 1))
        assertFalse(DownloadRules.videoUnsupported(videoTracks = 0, supportedVideoTracks = 0)) // audio-only or unknown
    }
}
