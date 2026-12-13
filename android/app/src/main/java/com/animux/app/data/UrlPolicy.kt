package com.animux.app.data

import java.net.URI

/*
 * Provider URLs are untrusted (docs/security/SECURITY_AUDIT.md, SEC-09).
 * ExoPlayer's DefaultDataSource and Coil also open file:, content:, asset: and
 * android.resource: URIs, so only these shapes are handed to them.
 */

private const val MAX_URL_LENGTH = 8192

private fun parse(url: String): URI? {
    if (url.isEmpty() || url.length > MAX_URL_LENGTH) return null
    if (url.any { it.code <= 0x20 || it.code == 0x7F }) return null
    return try { URI(url) } catch (_: Exception) { null }
}

/** https from anywhere, or plain http only to the in-process HLS proxy on 127.0.0.1. */
fun isPlayableUrl(url: String): Boolean {
    val uri = parse(url) ?: return false
    val host = uri.host ?: return false
    return when (uri.scheme?.lowercase()) {
        "https" -> host.isNotEmpty()
        "http" -> host == "127.0.0.1" && uri.port > 0
        else -> false
    }
}

/** Remote images (covers): https only. */
fun isHttpsUrl(url: String): Boolean {
    val uri = parse(url) ?: return false
    return uri.scheme.equals("https", ignoreCase = true) && !uri.host.isNullOrEmpty()
}
