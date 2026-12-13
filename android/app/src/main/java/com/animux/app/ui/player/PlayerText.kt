package com.animux.app.ui.player

import java.util.Locale

/** `7:58`, or `1:02:03` past an hour. */
fun shortClock(seconds: Double): String {
    val s = seconds.toLong().coerceAtLeast(0)
    return if (s >= 3600) "%d:%02d:%02d".format(s / 3600, s / 60 % 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
}

/** One line of the `$ animux status` panel; [highlight] is the part drawn in green (the CDN speed). */
data class StatusRow(val key: String, val highlight: String, val value: String)

fun statusRows(s: PlayerState): List<StatusRow> {
    val stream = s.stream
    val quality = when {
        s.videoHeight > 0 -> "${s.videoHeight}p"
        stream?.serverLabel?.isNotEmpty() == true -> stream.serverLabel
        else -> "—"
    }
    val source = stream?.source?.ifEmpty { null } ?: s.source.takeIf { it != AUTO } ?: "—"
    return listOf(
        StatusRow("fuente", "", "$source · $quality"),
        cdnRow(stream?.cdnBytesPerSecond ?: 0.0, stream?.cdnRatio ?: 0.0),
        StatusRow("proxy", "", if (stream == null) "—" else if (s.hls) "6 descargas a la vez" else "directo · sin proxy"),
        StatusRow("buffer", "", "${shortClock((s.bufferedS - s.positionS).coerceAtLeast(0.0))} por delante"),
    )
}

/** `1.4 MB/s · 5× el video`, with the same rounding as the episodes screen's cdn line. */
fun cdnRow(bytesPerSecond: Double, ratio: Double): StatusRow {
    if (ratio <= 0.0 || bytesPerSecond <= 0.0) return StatusRow("cdn", "", "sin medir")
    val speed = String.format(Locale.US, "%.1f", bytesPerSecond / 1_000_000.0)
    val times = String.format(Locale.US, "%.1f", ratio).removeSuffix(".0")
    return StatusRow("cdn", "$speed MB/s", " · $times× el video")
}

/** The subs button: the selected track's language, `subs off`, or `subs —` when there is no subtitle track. */
fun subsLabel(s: PlayerState): String = when {
    !s.hasSubtitles -> "subs —"
    !s.subtitlesOn -> "subs off"
    else -> "subs ${s.subtitleLang.ifEmpty { "on" }}"
}
