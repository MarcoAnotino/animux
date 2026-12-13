package com.animux.app.ui

import com.animux.app.data.Resume
import com.animux.app.entry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ContinuePointTest {
    private val list = (1..12).map { it.toString() }

    @Test fun unfinishedResumeKeepsEpisodeAndTime() {
        val r = Resume("3", 842.0, 1400.0)
        assertEquals(ContinuePoint("3", r), continuePoint(entry("a", resume = r), list))
        assertEquals(ContinuePoint("3", r), continuePoint(entry("a", resume = r), null))
    }

    @Test fun resumeInTheCreditsGoesToTheNextEpisodeWithoutTime() {
        val e = entry("a", resume = Resume("3", 1300.0, 1400.0), watched = listOf("1", "2", "3"))
        assertEquals(ContinuePoint("4", null), continuePoint(e, list))
    }

    @Test fun ninetyPercentCountsEvenBeforeTheWatchedListHasIt() {
        val e = entry("a", resume = Resume("3", 1260.0, 1400.0))
        assertTrue(resumeFinished(e, e.resume!!))
        assertEquals(ContinuePoint("4", null), continuePoint(e, list))
    }

    @Test fun watchedResumeAtZeroIsFinished() {
        // Ep 3 ended and the user left before ep 4 saved: resume can still name ep 3.
        val e = entry("a", resume = Resume("3", 0.0, 0.0), watched = listOf("3"))
        assertEquals(ContinuePoint("4", null), continuePoint(e, list))
    }

    @Test fun nextIsInNumericOrderIncludingDecimals() {
        val e = entry("a", resume = Resume("12", 1400.0, 1400.0), watched = listOf("12"))
        assertEquals(ContinuePoint("12.5", null), continuePoint(e, listOf("13", "12.5", "12", "1")))
    }

    @Test fun finishedLastEpisodeFallsBackToFirstUnseen() {
        val e = entry("a", resume = Resume("3", 1400.0, 1400.0), watched = listOf("1", "3"))
        assertEquals(ContinuePoint("2", null), continuePoint(e, listOf("1", "2", "3")))
    }

    @Test fun finishedEverythingHasNoTarget() {
        val e = entry("a", resume = Resume("3", 1400.0, 1400.0), watched = listOf("1", "2", "3"))
        assertNull(continuePoint(e, listOf("1", "2", "3")))
    }

    @Test fun noResumeIsFirstUnseen() {
        assertEquals(ContinuePoint("2", null), continuePoint(entry("a", watched = listOf("1")), list))
        assertEquals(ContinuePoint("1", null), continuePoint(null, list))
        assertNull(continuePoint(null, null))
        assertNull(continuePoint(entry("a"), null))
    }

    @Test fun withoutTheListNextIsOnlyGivenWhenKnowable() {
        val done = Resume("5", 1400.0, 1400.0)
        // Integer episode below the total: the next number is N + 1.
        assertEquals(ContinuePoint("6", null), continuePoint(entry("a", resume = done, total = 12), null))
        // Last episode, decimal episode or unknown total: the show, without an episode or a time.
        assertEquals(ContinuePoint(null, null), continuePoint(entry("a", resume = done, total = 5), null))
        assertEquals(ContinuePoint(null, null), continuePoint(entry("a", resume = done.copy(episode = "5.5"), total = 12), null))
        assertEquals(ContinuePoint(null, null), continuePoint(entry("a", resume = done, total = null), null))
    }

    @Test fun unknownDurationIsNotFinished() {
        val e = entry("a", resume = Resume("3", 500.0, 0.0))
        assertFalse(resumeFinished(e, e.resume!!))
    }
}
