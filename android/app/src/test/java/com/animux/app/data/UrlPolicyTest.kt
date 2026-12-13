package com.animux.app.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** SEC-09: only https streams, or the in-process proxy on loopback, reach the player. */
class UrlPolicyTest {
    @Test fun httpsAndLoopbackProxyArePlayable() {
        assertTrue(isPlayableUrl("https://cdn.example/v.m3u8?token=1"))
        assertTrue(isPlayableUrl("http://127.0.0.1:41234/secret/p/0.m3u8"))
    }

    @Test fun localSchemesAndCleartextAreNot() {
        listOf(
            "file:///data/data/com.animux.app/files/library.json",
            "content://com.example.provider/x",
            "asset:///x.mp4",
            "android.resource://com.animux.app/raw/x",
            "rtmp://cdn.example/live",
            "data:video/mp4;base64,AAAA",
            "http://cdn.example/v.mp4",
            "http://localhost:8080/x",
            "http://127.0.0.1.evil.example/x",
            "https://",
            "https://cdn.example/a b.mp4",
            "",
        ).forEach { assertFalse(it, isPlayableUrl(it)) }
    }

    @Test fun coversMustBeHttps() {
        assertTrue(isHttpsUrl("https://s4.anilist.co/cover.jpg"))
        listOf("http://s4.anilist.co/cover.jpg", "file:///etc/hosts", "content://x/y", "", "https://a b").forEach {
            assertFalse(it, isHttpsUrl(it))
        }
    }
}
