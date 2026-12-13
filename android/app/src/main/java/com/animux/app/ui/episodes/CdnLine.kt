package com.animux.app.ui.episodes

import java.util.Locale

/** `● cdn 1.4 MB/s · 5× más rápido que el video`, or `● cdn sin medir` when the facade measured nothing. */
fun cdnLine(bytesPerSecond: Double, ratio: Double): String {
    if (ratio <= 0.0 || bytesPerSecond <= 0.0) return "● cdn sin medir"
    val speed = String.format(Locale.US, "%.1f", bytesPerSecond / 1_000_000.0)
    val times = String.format(Locale.US, "%.1f", ratio).removeSuffix(".0")
    return "● cdn $speed MB/s · $times× más rápido que el video"
}
