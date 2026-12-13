package com.animux.app.ui.player

import org.junit.Assert.assertEquals
import org.junit.Test

class DoubleTapSeekTest {
    private val w = 1000f

    @Test fun singleTapTogglesAtOnce() {
        val t = DoubleTapSeek()
        assertEquals(TapAction.Toggle, t.onTap(800f, w, 0))
        assertEquals("taps far apart are two toggles", TapAction.Toggle, t.onTap(800f, w, 1_000))
    }

    @Test fun doubleTapRightSeeksForwardLeftBack() {
        val t = DoubleTapSeek()
        t.onTap(800f, w, 0)
        assertEquals(TapAction.Seek(10.0, undoToggle = true, totalS = 10.0), t.onTap(820f, w, 200))
        val l = DoubleTapSeek()
        l.onTap(100f, w, 0)
        assertEquals(TapAction.Seek(-10.0, undoToggle = true, totalS = -10.0), l.onTap(120f, w, 250))
    }

    @Test fun furtherTapsInAStreakKeepSeeking() {
        val t = DoubleTapSeek()
        t.onTap(800f, w, 0)
        t.onTap(800f, w, 200)
        assertEquals(TapAction.Seek(10.0, undoToggle = false, totalS = 20.0), t.onTap(800f, w, 450))
        assertEquals("streak over: back to toggling", TapAction.Toggle, t.onTap(800f, w, 2_000))
    }

    @Test fun tapsOnDifferentSidesAreNotADoubleTap() {
        val t = DoubleTapSeek()
        t.onTap(100f, w, 0)
        assertEquals(TapAction.Toggle, t.onTap(900f, w, 150))
    }
}
