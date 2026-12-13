package com.animux.app.ui.settings

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.animux.app.data.Settings
import com.animux.app.ui.home.ModeChips
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary
import com.animux.app.ui.theme.Yellow

@Composable
fun SettingsScreen(settings: Settings) {
    val mode by settings.mode.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val version = remember {
        runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull().orEmpty()
    }
    var showMono by remember { mutableStateOf(false) }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 24.dp),
        verticalArrangement = Arrangement.spacedBy(22.dp),
    ) {
        Text("$ ajustes", color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium)
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("modo por defecto", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            ModeChips(mode, settings::setMode)
            Text("Se usa al buscar y al abrir un anime nuevo.", color = TextMuted, fontSize = 12.sp)
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("versión", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            Text("animux $version", color = TextSecondary, fontSize = 13.sp)
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("licencias", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            Text("animux · GNU General Public License v3.0", color = TextSecondary, fontSize = 13.sp,
                modifier = Modifier.heightIn(min = 32.dp))
            Box(
                Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button) { showMono = true },
                contentAlignment = Alignment.CenterStart,
            ) { Text("JetBrains Mono · SIL Open Font License 1.1  ›", color = Yellow, fontSize = 13.sp) }
        }
    }

    if (showMono) {
        val text = remember {
            runCatching {
                context.assets.open("licenses/JetBrainsMono-OFL.txt").bufferedReader().use { it.readText() }
            }.getOrElse { "No se pudo leer la licencia." }
        }
        AlertDialog(
            onDismissRequest = { showMono = false },
            containerColor = Surface,
            title = { Text("JetBrains Mono · OFL 1.1", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold) },
            text = { Text(text, color = TextSecondary, fontSize = 11.sp, modifier = Modifier.verticalScroll(rememberScrollState())) },
            confirmButton = {
                TextButton(onClick = { showMono = false }, Modifier.heightIn(min = 48.dp)) { Text("cerrar", color = Yellow) }
            },
        )
    }
}
