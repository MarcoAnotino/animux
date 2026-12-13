package com.animux.app.ui.settings

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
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
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.animux.app.data.Settings
import com.animux.app.ui.home.ModeChips
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary
import com.animux.app.ui.theme.Yellow
import java.io.IOException
import java.io.InputStream
import java.time.LocalDate

@Composable
fun SettingsScreen(settings: Settings, vm: SettingsViewModel) {
    val mode by settings.mode.collectAsStateWithLifecycle()
    val ui by vm.state.collectAsStateWithLifecycle()
    val mobileData by settings.mobileData.collectAsStateWithLifecycle()
    val hd by settings.hdDownloads.collectAsStateWithLifecycle()
    LifecycleStartEffect(vm) { vm.refreshSpace(); onStopOrDispose { } }
    val context = LocalContext.current
    val exportLauncher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        if (uri != null) vm.export { text ->
            val out = context.contentResolver.openOutputStream(uri, "wt") ?: throw IOException("no se pudo abrir el archivo")
            out.use { it.write(text.toByteArray(Charsets.UTF_8)) }
        }
    }
    val importLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            val bytes = runCatching {
                context.contentResolver.openInputStream(uri)?.use { readCapped(it, SettingsViewModel.MAX_BACKUP_BYTES + 1) }
            }.getOrNull()
            if (bytes == null) vm.cancelImport() else vm.pickImport(String(bytes, Charsets.UTF_8))
        }
    }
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
            Text("biblioteca", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            ActionRow("exportar biblioteca  ›", enabled = !ui.busy) {
                exportLauncher.launch("animux-biblioteca-${LocalDate.now()}.json")
            }
            ActionRow("importar biblioteca  ›", enabled = !ui.busy) {
                importLauncher.launch(arrayOf("application/json", "text/plain", "application/octet-stream"))
            }
            if (ui.pendingImport != null) {
                Text("reemplazar biblioteca actual?", color = TextPrimary, fontSize = 13.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                    ActionRow("sí", enabled = true, onClick = vm::confirmImport)
                    ActionRow("no", enabled = true, onClick = vm::cancelImport)
                }
            }
            if (ui.status.isNotEmpty()) Text(ui.status, color = TextSecondary, fontSize = 12.sp)
            Text("Copia tu biblioteca e historial a un archivo, o recupéralos desde uno.", color = TextMuted, fontSize = 12.sp)
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("descargas", color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            ToggleRow("descargar con datos móviles", mobileData, vm::setMobileData)
            ToggleRow("descargas en 1080p", hd, vm::setHdDownloads)
            Text("espacio usado: ${ui.spaceUsed}", color = TextSecondary, fontSize = 13.sp, modifier = Modifier.heightIn(min = 32.dp))
            ActionRow("borrar todas las descargas  ›", enabled = !ui.confirmDeleteDownloads, onClick = vm::deleteAllDownloads)
            if (ui.confirmDeleteDownloads) {
                Text("borrar todos los episodios descargados?", color = TextPrimary, fontSize = 13.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                    ActionRow("sí", enabled = true, onClick = vm::confirmDeleteAllDownloads)
                    ActionRow("no", enabled = true, onClick = vm::cancelDeleteAllDownloads)
                }
            }
            if (ui.downloadsStatus.isNotEmpty()) Text(ui.downloadsStatus, color = TextSecondary, fontSize = 12.sp)
            Text(
                "Sin datos móviles, las descargas esperan a una red Wi-Fi. Los episodios se guardan solo dentro de animux.",
                color = TextMuted, fontSize = 12.sp,
            )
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

@Composable
private fun ActionRow(label: String, enabled: Boolean, onClick: () -> Unit) {
    Box(
        Modifier.heightIn(min = 48.dp).widthIn(min = 48.dp).clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.CenterStart,
    ) { Text(label, color = if (enabled) Yellow else TextMuted, fontSize = 13.sp) }
}

@Composable
private fun ToggleRow(label: String, on: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(value = on, role = Role.Switch, onValueChange = onChange),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, color = TextSecondary, fontSize = 13.sp)
        Text(if (on) "● sí" else "○ no", color = if (on) Yellow else TextMuted, fontSize = 13.sp)
    }
}

/** Reads at most [limit] bytes, so a huge picked file cannot fill memory. */
private fun readCapped(input: InputStream, limit: Int): ByteArray {
    val out = java.io.ByteArrayOutputStream()
    val buffer = ByteArray(64 * 1024)
    while (out.size() < limit) {
        val n = input.read(buffer, 0, minOf(buffer.size, limit - out.size()))
        if (n < 0) break
        out.write(buffer, 0, n)
    }
    return out.toByteArray()
}
