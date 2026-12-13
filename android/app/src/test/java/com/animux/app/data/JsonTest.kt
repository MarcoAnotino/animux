package com.animux.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class JsonTest {
    @Test
    fun nonHttpsCoversAreDropped() {
        val local = Json.details("""{"ok":true,"cover_url":"file:///data/data/com.animux.app/files/library.json","synopsis":"s","total_episodes":3}""")
        assertEquals("", (local as Reply.Ok).value.coverUrl)
        val https = Json.details("""{"ok":true,"cover_url":"https://s4.anilist.co/c.jpg","synopsis":"s","total_episodes":3}""")
        assertEquals("https://s4.anilist.co/c.jpg", (https as Reply.Ok).value.coverUrl)
    }

    @Test
    fun decodesSearchReply() {
        val reply = Json.search(
            """{"ok":true,"items":[{"id":"jkanime:https://jkanime.net/x/","title":"Frieren","total_episodes":28,"extractor":"jkanime"},
            {"id":"b","title":"B","total_episodes":"","extractor":"miruro"}]}""",
        )
        val items = (reply as Reply.Ok).value
        assertEquals(2, items.size)
        assertEquals("jkanime:https://jkanime.net/x/", items[0].id)
        assertEquals(28, items[0].totalEpisodes)
        assertEquals(0, items[1].totalEpisodes)
        assertEquals("miruro", items[1].extractor)
    }

    @Test
    fun decodesErrorReply() {
        val reply = Json.search("""{"ok":false,"error":"sin red"}""")
        assertEquals("sin red", (reply as Reply.Err).message)
        assertTrue(Json.library("not json") is Reply.Err)
    }

    @Test
    fun streamMissingCdnFieldsDefaultToZero() {
        val reply = Json.episode(
            """{"ok":true,"result":{"url":"u","referer":"r","origin":"o","extractor":"e","audio_lang":"ja",
            "subtitle_url":"","ext":"m3u8","source":"s","server_label":"L"}}""",
        )
        val stream = (reply as Reply.Ok).value
        assertEquals(0.0, stream.cdnBytesPerSecond, 0.0)
        assertEquals(0.0, stream.cdnRatio, 0.0)
        assertEquals("u", stream.url)
        assertEquals("L", stream.serverLabel)
    }

    @Test
    fun libraryEntryWithoutProgressOrResume() {
        val reply = Json.library(
            """{"ok":true,"entries":[{"id":"a","title":"A","status":"watching","language":"es","mode":"sub",
            "watched_episodes":["1","2"],"last_episode":null,"total_episodes":null,"favorite":true}]}""",
        )
        val entry = (reply as Reply.Ok).value.single()
        assertNull(entry.resume)
        assertNull(entry.lastEpisode)
        assertNull(entry.totalEpisodes)
        assertTrue(entry.progress.isEmpty())
        assertEquals(listOf("1", "2"), entry.watchedEpisodes)
        assertTrue(entry.favorite)
    }

    @Test
    fun decimalEpisodeKeysKept() {
        val reply = Json.progress(
            """{"ok":true,"watched":false,"entry":{"id":"a","title":"A","status":"watching","language":"en","mode":"sub",
            "watched_episodes":["5.5"],"last_episode":"5.5","total_episodes":12,"favorite":false,
            "resume":{"episode":"5.5","position_s":10.5,"duration_s":1400},"progress":{"6.5":42.0}}}""",
        )
        val entry = (reply as Reply.Ok).value.entry
        assertEquals(42.0, entry.progress["6.5"]!!, 0.0)
        assertEquals("5.5", entry.resume!!.episode)
        assertEquals(1400.0, entry.resume!!.durationS, 0.0)
        assertEquals(listOf("5.5"), entry.watchedEpisodes)
    }

    @Test
    fun decodesBackupReplies() {
        assertEquals("{}", (Json.backupText("""{"ok":true,"text":"{}"}""") as Reply.Ok).value)
        assertEquals(BackupCounts(3, 5), (Json.backupCounts("""{"ok":true,"library":3,"history":5}""") as Reply.Ok).value)
        assertEquals("respaldo inválido", (Json.backupCounts("""{"ok":false,"error":"respaldo inválido"}""") as Reply.Err).message)
    }
}
