package com.animux.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeFeedJsonTest {
    private fun ok(raw: String) = (Json.homeFeed(raw) as Reply.Ok).value

    private fun latest(id: String, episode: String = "11", title: String = "Kanata", image: String = "") =
        """{"id":"$id","title":"$title","episode":"$episode","image":"$image","fresh":true}"""

    @Test
    fun decodesAllSections() {
        val feed = ok(
            """{"ok":true,"stale":false,
            "latest":[${latest("animeav1:https://animeav1.com/media/kanata-kara", image = "https://cdn.animeav1.com/t/1.jpg")}],
            "airing":[{"title":"Kyoufu Collector","image":"https://s4.anilist.co/c.jpg","next_episode":"10","next_weekday":"jue"}],
            "trending":[{"title":"One Piece","image":"","status":"en emisión"}],
            "upcoming":[{"title":"Cyborg 009","image":"","day":"09","month":"ene"}]}""",
        )
        assertEquals(
            listOf(LatestEpisode("animeav1:https://animeav1.com/media/kanata-kara", "Kanata", "11", "https://cdn.animeav1.com/t/1.jpg", true)),
            feed.latest,
        )
        assertEquals(listOf(FeedTitle("Kyoufu Collector", "https://s4.anilist.co/c.jpg", "ep 10 · jue")), feed.airing)
        assertEquals(listOf(FeedTitle("One Piece", "", "en emisión")), feed.trending)
        assertEquals(listOf(UpcomingTitle("Cyborg 009", "", "09", "ene")), feed.upcoming)
    }

    @Test
    fun nonHttpsImagesAreDropped() {
        val feed = ok(
            """{"ok":true,"latest":[${latest("jkanime:https://jkanime.net/a/", image = "javascript:alert(1)")}],
            "airing":[],"trending":[{"title":"T","image":"http://x.test/a.jpg","status":"terminado"}],"upcoming":[]}""",
        )
        assertEquals("", feed.latest.single().image)
        assertEquals("", feed.trending.single().image)
    }

    @Test
    fun latestWithForeignIdOrBadEpisodeIsDropped() {
        val feed = ok(
            """{"ok":true,"airing":[],"trending":[],"upcoming":[],"latest":[
            ${latest("miruro:https://evil.test/x")},
            ${latest("animeav1:https://animeav1.com/media/../x")},
            ${latest("animeav1:https://animeav1.com/media/ok", episode = "11<script>")},
            ${latest("jkanime:https://jkanime.net/ok/", title = " ")},
            ${latest("jkanime:https://jkanime.net/good/")}]}""",
        )
        assertEquals(listOf("jkanime:https://jkanime.net/good/"), feed.latest.map { it.id })
    }

    @Test
    fun longTitlesAreCutAndListsCapped() {
        val many = (1..20).joinToString(",") { latest("jkanime:https://jkanime.net/s$it/", title = "x".repeat(500)) }
        val feed = ok("""{"ok":true,"latest":[$many],"airing":[],"trending":[],"upcoming":[]}""")
        assertEquals(12, feed.latest.size)
        assertTrue(feed.latest.all { it.title.length == 120 })
    }

    @Test
    fun airingNoteKeepsOnlyKnownWeekdays() {
        val feed = ok(
            """{"ok":true,"latest":[],"trending":[],"upcoming":[],"airing":[
            {"title":"A","image":"","next_episode":"3","next_weekday":"<b>"},
            {"title":"B","image":"","next_episode":"","next_weekday":""},
            {"title":"C","image":"","next_episode":"x9","next_weekday":"lun"}]}""",
        )
        assertEquals(listOf("ep 3", "", ""), feed.airing.map { it.note })
    }

    @Test
    fun upcomingWithBadDateIsDroppedAndTrendingStatusIsNormalised() {
        val feed = ok(
            """{"ok":true,"latest":[],"airing":[],
            "trending":[{"title":"T","image":"","status":"<script>"}],
            "upcoming":[{"title":"U","image":"","day":"99","month":"ene"},{"title":"V","image":"","day":"01","month":"xyz"}]}""",
        )
        assertEquals("", feed.trending.single().note)
        assertTrue(feed.upcoming.isEmpty())
    }

    @Test
    fun malformedItemsAreSkippedNotFatal() {
        val feed = ok("""{"ok":true,"latest":[3,null,"x"],"airing":"no","upcoming":[]}""")
        assertEquals(HomeFeed.EMPTY, feed)
    }

    @Test
    fun errorReplyIsErr() {
        assertEquals(Reply.Err("x"), Json.homeFeed("""{"ok":false,"error":"x"}"""))
    }

    @Test
    fun duplicatesAreDroppedSoListKeysStayUnique() {
        val feed = ok(
            """{"ok":true,
            "latest":[${latest("jkanime:https://jkanime.net/a/")},${latest("jkanime:https://jkanime.net/a/")},${latest("jkanime:https://jkanime.net/a/", episode = "12")}],
            "airing":[{"title":"A","image":"","next_episode":"1","next_weekday":"lun"},{"title":"<b>A</b>","image":"","next_episode":"","next_weekday":""}],
            "trending":[{"title":"T","image":"","status":"terminado"},{"title":"T ","image":"","status":"terminado"}],
            "upcoming":[{"title":"U","image":"","day":"01","month":"ene"},{"title":"U","image":"","day":"02","month":"ene"}]}""",
        )
        assertEquals(2, feed.latest.size)
        assertEquals(listOf("A"), feed.airing.map { it.title })
        assertEquals(1, feed.trending.size)
        assertEquals(1, feed.upcoming.size)
    }

    @Test
    fun imagesOnlyFromTheKnownCoverHosts() {
        fun image(url: String) = ok("""{"ok":true,"latest":[],"airing":[],"upcoming":[],"trending":[{"title":"T","image":"$url","status":"terminado"}]}""").trending.single().image
        assertEquals("https://s4.anilist.co/file/c.jpg", image("https://s4.anilist.co/file/c.jpg"))
        assertEquals("https://cdn.animeav1.com/t/1.jpg", image("https://cdn.animeav1.com/t/1.jpg"))
        assertEquals("https://cdn.jkdesa.com/a/b.jpg", image("https://cdn.jkdesa.com/a/b.jpg"))
        assertEquals("", image("https://192.168.1.1/x.jpg"))
        assertEquals("", image("https://localhost/x.jpg"))
        assertEquals("", image("https://tracker.example/pixel.gif"))
        assertEquals("", image("https://s4.anilist.co.evil.test/c.jpg"))
    }

    @Test
    fun staleFlagIsRead() {
        val empty = """"latest":[],"airing":[],"trending":[],"upcoming":[]"""
        assertEquals(true, ok("""{"ok":true,"stale":true,$empty}""").stale)
        assertEquals(false, ok("""{"ok":true,$empty}""").stale)
    }
}
