package com.animux.app.data.downloads

/** Resource limits for downloads; see the design doc (no download may fill the phone). */
object DownloadRules {
    /** An episode does not start with less than this free. */
    const val MIN_FREE_BYTES = 1_000_000_000L
    /** An episode bigger than this is cancelled. */
    const val MAX_EPISODE_BYTES = 3_000_000_000L
    const val MAX_QUEUE = 300
    const val SD_CAP = 720
    const val HD_CAP = 1080

    /** The highest height at or under the cap (720, or 1080 with [hd]); if all are above it, the lowest. */
    fun pickVideoHeight(available: List<Int>, hd: Boolean): Int? {
        val cap = if (hd) HD_CAP else SD_CAP
        return available.filter { it <= cap }.maxOrNull() ?: available.minOrNull()
    }

    fun canStart(freeBytes: Long): Boolean = freeBytes >= MIN_FREE_BYTES

    /** While downloading, free space may not fall under this: a download never fills the phone. */
    const val MIN_FREE_WHILE_DOWNLOADING = 300_000_000L

    fun canContinue(freeBytes: Long): Boolean = freeBytes >= MIN_FREE_WHILE_DOWNLOADING

    /**
     * An unfinished download whose URL differs from the new resolve is removed before the new one is
     * added. Media3 would otherwise merge them, and the old URL's bytes stay in the cache unreachable.
     */
    /** Video tracks exist and the phone can decode none of them (no tracks at all: nothing to judge). */
    fun videoUnsupported(videoTracks: Int, supportedVideoTracks: Int): Boolean = videoTracks > 0 && supportedVideoTracks == 0

    fun mustReplace(existingUri: String?, existingCompleted: Boolean, newUri: String): Boolean =
        existingUri != null && !existingCompleted && existingUri != newUri
}
