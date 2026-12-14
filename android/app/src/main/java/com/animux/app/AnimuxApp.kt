package com.animux.app

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.compose.rememberNavController
import com.animux.app.data.AnimuxBackend
import com.animux.app.data.Settings
import com.animux.app.ui.AnimuxNavHost
import com.animux.app.ui.BottomBar
import com.animux.app.ui.theme.AnimuxTheme

@Composable
fun AnimuxApp(backend: AnimuxBackend, settings: Settings, onHomeReady: () -> Unit = {}) {
    AnimuxTheme {
        val nav = rememberNavController()
        Scaffold(
            modifier = Modifier.fillMaxSize(),
            bottomBar = { BottomBar(nav) },
        ) { padding ->
            AnimuxNavHost(nav, backend, settings, Modifier.padding(padding), onHomeReady)
        }
    }
}
