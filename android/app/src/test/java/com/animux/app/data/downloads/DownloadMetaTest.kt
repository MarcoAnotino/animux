package com.animux.app.data.downloads

import com.animux.app.data.Mode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DownloadMetaTest {
    private val meta = DownloadMeta(
        seriesId = "miruro:1", seriesTitle = "Frieren", mode = Mode.SUB_EN, episode = "3",
        subtitlePath = "/data/subs/ab.vtt", subtitleMime = "text/vtt", subtitleLang = "en",
        audioLang = "ja", referer = "https://r.example/", origin = "https://o.example", subtitlesByDefault = true,
    )

    @Test fun roundTrip() {
        assertEquals(meta, DownloadMeta.fromJson(meta.toJson()))
        assertEquals(DownloadKey("miruro:1", Mode.SUB_EN, "3"), meta.key)
    }

    @Test fun rejectsGarbage() {
        assertNull(DownloadMeta.fromJson("{".toByteArray()))
        assertNull(DownloadMeta.fromJson("""{"seriesId":"x"}""".toByteArray()))
        assertNull(DownloadMeta.fromJson(ByteArray(0)))
    }
}
