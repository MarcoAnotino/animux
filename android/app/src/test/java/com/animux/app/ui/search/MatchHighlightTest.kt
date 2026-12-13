package com.animux.app.ui.search

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MatchHighlightTest {
    @Test fun fuzzyMatchesCharactersInOrder() {
        val title = "Sousou no Frieren"
        val ranges = highlight("frrn", title)
        assertEquals(listOf(10..10, 11..11, 14..14, 16..16), ranges)
        assertEquals("Frrn", ranges.joinToString("") { title.substring(it) })
    }

    @Test fun noMatchIsEmpty() {
        assertTrue(highlight("xyz", "abc").isEmpty())
    }

    @Test fun contiguousSubstringIsOneRange() {
        assertEquals(listOf(10..16), highlight("frieren", "Sousou no Frieren 2nd Season"))
    }

    @Test fun ignoresAccentsAndCase() {
        assertEquals(listOf(0..4), highlight("anime", "Ánime"))
        assertEquals(listOf(0..1), highlight("mu", "Mú"))
        assertEquals(listOf(0..1), highlight("MU", "mu"))
    }

    @Test fun blankQueryIsEmpty() {
        assertTrue(highlight("", "abc").isEmpty())
        assertTrue(highlight("  ", "abc").isEmpty())
    }
}
