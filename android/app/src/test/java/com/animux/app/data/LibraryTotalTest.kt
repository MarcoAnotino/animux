package com.animux.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** `libraryTotal` must send what the desktop's `library_total_from_episodes` sends for the same list. */
class LibraryTotalTest {
    private val oneToTwelve = (1..12).map { it.toString() }

    @Test fun lastNumberNotCount() {
        // Count is 14; the desktop sends the last episode number.
        assertEquals("13", libraryTotal(oneToTwelve + listOf("12.5", "13")))
    }

    @Test fun listStartingAtZero() {
        assertEquals("12", libraryTotal(listOf("0") + oneToTwelve))
    }

    @Test fun decimalLastIsSentVerbatim() {
        assertEquals("12.5", libraryTotal(oneToTwelve + "12.5"))
    }

    @Test fun orderIsNumericNotFacadeOrder() {
        assertEquals("10", libraryTotal(listOf("10", "2", "9", "1")))
    }

    @Test fun nothingUsable() {
        assertNull(libraryTotal(emptyList()))
        assertNull(libraryTotal(listOf("SP")))
    }

    @Test fun nonNumericSortsFirstLikeSortN() {
        assertEquals("2", libraryTotal(listOf("1", "SP", "2")))
    }

    @Test fun lastLineThatIsNotDigitsAndDotsSendsNothing() {
        // `sort -n` ranks "13a" as 13, it is the last line, and the desktop's case pattern rejects it.
        assertNull(libraryTotal(listOf("1", "2", "13a")))
    }
}
