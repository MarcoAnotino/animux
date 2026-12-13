package com.animux.app

import android.app.PictureInPictureParams
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.util.Rational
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
        setContent { AnimuxApp(backend, settings) }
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
