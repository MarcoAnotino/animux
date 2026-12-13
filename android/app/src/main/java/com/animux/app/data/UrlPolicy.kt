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

/**
 * Download sources (playlists, segments, keys): https to a public host. Downloads skip the Python
 * proxy, so this is their copy of its private-host block (SEC-05, SEC-25). Only literal addresses
 * and localhost names are recognized, never resolved: a public name that resolves to a private
 * address (T19) stays a documented residual risk, as in Python.
 */
fun isDownloadableUrl(url: String): Boolean {
    if (!isHttpsUrl(url)) return false
    val host = parse(url)?.host?.lowercase()?.trimEnd('.') ?: return false
    return !isPrivateHost(host)
}

private val DOTTED_QUAD = Regex("""\d{1,3}(\.\d{1,3}){3}""")
/** Numeric shapes Java and libc also read as IPv4 ("2130706433", "127.1", "0x7f.0.0.1", "0177.0.0.1"). */
private val NUMERIC_HOST = Regex("""(0x[0-9a-f]+|\d+)(\.(0x[0-9a-f]+|\d+)){0,3}""")

private fun isPrivateHost(host: String): Boolean {
    if (host == "localhost" || host.endsWith(".localhost")) return true
    if (host.startsWith("[") || host.contains(':')) return isPrivateV6(host.removePrefix("[").removeSuffix("]"))
    if (DOTTED_QUAD.matches(host) && host.split('.').none { it.length > 1 && it.startsWith('0') }) {
        val o = host.split('.').map { it.toInt() }
        return o.any { it > 255 } || isPrivateV4(o)
    }
    // Any other all-numeric form is an obfuscated address: refuse rather than guess what it means.
    return NUMERIC_HOST.matches(host)
}

private fun isPrivateV4(o: List<Int>): Boolean {
    val (a, b) = o
    return a == 0 || a == 10 || a == 127 || (a == 169 && b == 254) || (a == 172 && b in 16..31) ||
        (a == 192 && b == 168) || (a == 100 && b in 64..127) || (a == 192 && b == 0 && o[2] == 0) || a >= 224
}

private fun isPrivateV6(literal: String): Boolean {
    if (literal.isEmpty() || literal.any { !(it.isLetterOrDigit() || it == ':' || it == '.') }) return true
    // A literal with ':' never triggers a DNS lookup.
    val address = try { java.net.InetAddress.getByName(literal) } catch (_: Exception) { return true }
    val bytes = address.address
    if (address is java.net.Inet4Address) return isPrivateV4(bytes.map { it.toInt() and 0xff })
    val mappedV4 = bytes.take(10).all { it.toInt() == 0 } && bytes[10].toInt() == -1 && bytes[11].toInt() == -1
    if (mappedV4) return isPrivateV4(bytes.drop(12).map { it.toInt() and 0xff })
    return address.isLoopbackAddress || address.isAnyLocalAddress || address.isLinkLocalAddress ||
        address.isSiteLocalAddress || address.isMulticastAddress || (bytes[0].toInt() and 0xfe) == 0xfc
}
