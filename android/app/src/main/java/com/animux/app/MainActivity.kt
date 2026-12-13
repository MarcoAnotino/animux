package com.animux.app

import android.os.Bundle
import android.graphics.Color
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.PythonBridge
import com.animux.app.data.Settings
import com.animux.app.data.SharedPrefsSettings

class MainActivity : ComponentActivity() {
    private val backend: AnimuxBackend by lazy { PythonBridge(this) }

    private val settings: Settings by lazy { SharedPrefsSettings(this) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
        )
        setContent { AnimuxApp(backend, settings) }
    }
}
