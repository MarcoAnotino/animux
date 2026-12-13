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

    /** Downloads skip the Python proxy, so Kotlin blocks LAN, loopback and metadata hosts itself (SEC-05/T19). */
    @Test fun downloadUrlsRejectPrivateAndLocalHosts() {
        listOf("https://cdn.example/a.m3u8", "https://8.8.8.8/x.mp4", "https://[2001:4860::1]/x", "https://172.32.0.1/x").forEach {
            assertTrue(it, isDownloadableUrl(it))
        }
        listOf(
            "http://cdn.example/x", "https://127.0.0.1/x", "https://localhost/x", "https://a.localhost/x",
            "https://10.0.0.5/x", "https://172.16.3.4/x", "https://192.168.1.1/x", "https://169.254.169.254/latest",
            "https://0.0.0.0/x", "https://100.64.0.1/x", "https://224.0.0.1/x", "https://255.255.255.255/x",
            "https://[::1]/x", "https://[fe80::1]/x", "https://[fd00::1]/x", "https://[::ffff:127.0.0.1]/x", "https://[::]/x",
            "https://2130706433/x", "https://127.1/x", "https://0x7f.0.0.1/x", "https://017700000001/x", "file:///etc/hosts", "",
        ).forEach { assertFalse(it, isDownloadableUrl(it)) }
    }
}
