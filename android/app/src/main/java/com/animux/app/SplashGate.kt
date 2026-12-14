package com.animux.app

import android.os.SystemClock

/**
 * Keeps the system splash on screen until Inicio has its sections (see HomeState.ready), so the
 * app does not open on an empty Inicio. Never longer than [maxWaitMs]: a slow phone or network
 * must not hold the user on the logo.
 */
class SplashGate(private val maxWaitMs: Long, private val now: () -> Long = SystemClock::uptimeMillis) {
    private val started = now()

    @Volatile private var released = false

    fun release() {
        released = true
    }

    fun keep(): Boolean = !released && now() - started < maxWaitMs
}
