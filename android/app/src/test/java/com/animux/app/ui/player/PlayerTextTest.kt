package com.animux.app.ui.player

import com.animux.app.data.Stream
import org.junit.Assert.assertEquals
import org.junit.Test

class PlayerTextTest {
    private val stream = Stream(
        url = "u", referer = "", origin = "", extractor = "jkanime", audioLang = "ja", subtitleUrl = "", ext = "m3u8",
        cdnBytesPerSecond = 1_400_000.0, cdnRatio = 5.0, source = "jkanime", serverLabel = "JKPlayer",
    )

    @Test fun statusPanelMatchesMockup() {
        val s = PlayerState(stream = stream, hls = true, videoHeight = 1080, positionS = 842.0, bufferedS = 1320.0)
        val rows = statusRows(s).map { it.key to it.highlight + it.value }
        assertEquals(
            listOf(
                "fuente" to "jkanime · 1080p",
                "cdn" to "1.4 MB/s · 5× el video",
                "proxy" to "6 descargas a la vez",
                "buffer" to "7:58 por delante",
            ),
            rows,
        )
    }

    @Test fun directAndUnmeasured() {
        val s = PlayerState(stream = stream.copy(cdnRatio = 0.0, ext = "mp4"), hls = false)
        val rows = statusRows(s).associate { it.key to it.highlight + it.value }
        assertEquals("jkanime · JKPlayer", rows["fuente"])
        assertEquals("sin medir", rows["cdn"])
        assertEquals("directo · sin proxy", rows["proxy"])
        assertEquals("0:00 por delante", rows["buffer"])
        assertEquals("1:02:03", shortClock(3723.0))
    }

    @Test fun subsLabelShowsSelectedTrackLanguageOrOff() {
        assertEquals("subs —", subsLabel(PlayerState(hasSubtitles = false)))
        assertEquals("subs en", subsLabel(PlayerState(hasSubtitles = true, subtitlesOn = true, subtitleLang = "en")))
        assertEquals("subs off", subsLabel(PlayerState(hasSubtitles = true, subtitlesOn = false, subtitleLang = "en")))
        assertEquals("subs on", subsLabel(PlayerState(hasSubtitles = true, subtitlesOn = true, subtitleLang = "")))
    }
}
