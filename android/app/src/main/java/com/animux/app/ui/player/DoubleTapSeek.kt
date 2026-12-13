package com.animux.app.ui.player

sealed interface TapAction {
    /** A single tap: show or hide the controls (no delay). */
    data object Toggle : TapAction

    /** A double tap (or a further tap in a streak): seek by [deltaS]; [undoToggle] reverts the first tap's toggle. */
    data class Seek(val deltaS: Double, val undoToggle: Boolean, val totalS: Double) : TapAction
}

/** Decides what a tap on the video does: left half −10 s, right half +10 s on a double tap. */
class DoubleTapSeek(private val windowMs: Long = 300, private val stepS: Double = 10.0) {
    private var lastTapMs = Long.MIN_VALUE / 2
    private var lastSide = 0
    private var streak = false
    private var totalS = 0.0

    fun onTap(x: Float, width: Float, nowMs: Long): TapAction {
        val side = if (x < width / 2) -1 else 1
        val close = nowMs - lastTapMs <= windowMs && side == lastSide
        lastTapMs = nowMs
        lastSide = side
        if (!close) {
            streak = false
            return TapAction.Toggle
        }
        val undo = !streak // the first tap of the pair toggled the controls; give that back
        if (!streak) totalS = 0.0
        streak = true
        totalS += side * stepS
        return TapAction.Seek(side * stepS, undoToggle = undo, totalS = totalS)
    }
}
