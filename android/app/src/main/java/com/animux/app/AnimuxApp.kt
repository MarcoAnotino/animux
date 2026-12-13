package com.animux.app

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.compose.rememberNavController
import com.animux.app.data.AnimuxBackend
import com.animux.app.ui.AnimuxNavHost
import com.animux.app.ui.BottomBar
import com.animux.app.ui.theme.AnimuxTheme

@Composable
fun AnimuxApp(backend: AnimuxBackend) {
    AnimuxTheme {
        val nav = rememberNavController()
        Scaffold(
            modifier = Modifier.fillMaxSize(),
            bottomBar = { BottomBar(nav) },
        ) { padding ->
            AnimuxNavHost(nav, backend, Modifier.padding(padding))
        }
    }
}
