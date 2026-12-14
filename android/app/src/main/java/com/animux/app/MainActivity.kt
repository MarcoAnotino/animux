package com.animux.app

import android.app.PictureInPictureParams
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.util.Rational
import android.view.View
import android.view.ViewTreeObserver
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Settings
import com.animux.app.ui.player.PipHost

class MainActivity : ComponentActivity(), PipHost {
    // Owned by the application, not the activity: see AnimuxApplication.
    internal val backend: AnimuxBackend get() = (application as AnimuxApplication).backend

    internal val settings: Settings get() = (application as AnimuxApplication).settings

    private var pipEnabled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
        )
        // Only on a fresh start: a recreated activity (rotation, return from PiP) has its screen.
        val splash = if (savedInstanceState == null) SplashGate(SPLASH_MAX_WAIT_MS) else null
        setContent { AnimuxApp(backend, settings, onHomeReady = { splash?.release() }) }
        if (splash != null) holdFirstFrame(splash)
    }

    /** No frame is drawn, so the system splash stays, while [splash] says to keep it. */
    private fun holdFirstFrame(splash: SplashGate) {
        val content = findViewById<View>(android.R.id.content)
        content.viewTreeObserver.addOnPreDrawListener(object : ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                if (splash.keep()) return false
                content.viewTreeObserver.removeOnPreDrawListener(this)
                return true
            }
        })
        // A cancelled draw is retried each frame; this one makes sure the maximum is noticed.
        content.postDelayed({ content.invalidate() }, SPLASH_MAX_WAIT_MS)
    }

    /** A queue left by a killed or timed-out run resumes when the app is opened again. */
    override fun onStart() {
        super.onStart()
        val downloads = (application as AnimuxApplication).downloads
        if (downloads.hasPendingWork() && !downloads.state.value.running) DownloadsService.start(this)
    }

    /** The player calls this as playback starts and stops: PiP only while something plays. */
    override fun setPipEnabled(enabled: Boolean) {
        if (pipEnabled == enabled) return
        pipEnabled = enabled
        setPictureInPictureParams(pipParams())
    }

    private fun pipParams(): PictureInPictureParams = PictureInPictureParams.Builder()
        .setAspectRatio(Rational(16, 9))
        .apply {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                setAutoEnterEnabled(pipEnabled)
                setSeamlessResizeEnabled(false)
            }
        }
        .build()

    // Before Android 12 there is no auto-enter: enter PiP when the user leaves (Home, recents).
    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        if (pipEnabled && Build.VERSION.SDK_INT < Build.VERSION_CODES.S) enterPictureInPictureMode(pipParams())
    }
}

private const val SPLASH_MAX_WAIT_MS = 4_000L
