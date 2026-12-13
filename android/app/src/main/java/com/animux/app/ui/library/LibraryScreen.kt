package com.animux.app.ui.library

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.animux.app.data.LibraryEntry
import com.animux.app.data.Mode
import com.animux.app.data.downloads.DownloadKey
import com.animux.app.data.downloads.gigabytes
import com.animux.app.ui.ErrorLine
import com.animux.app.ui.StatusLine
import com.animux.app.ui.theme.Accent
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.OnAccent
import com.animux.app.ui.theme.RowDivider
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary
import com.animux.app.ui.theme.Yellow

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LibraryScreen(
    vm: LibraryViewModel,
    onOpen: (id: String, title: String, mode: Mode) -> Unit,
    onPlay: (id: String, title: String, mode: Mode, episode: String) -> Unit,
) {
    val s by vm.state.collectAsStateWithLifecycle()
    // Playback and Episodios change the library: reload whenever this screen returns.
    LifecycleStartEffect(vm) { vm.refresh(); onStopOrDispose { } }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = 24.dp, bottom = 24.dp)) {
        item {
            Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("$ biblioteca", color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                FlowRow(Modifier.semantics { contentDescription = "Listas" }, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    val counts = s.counts
                    LibraryTab.entries.forEach { tab ->
                        TabPill(tab, counts[tab] ?: 0, tab == s.tab) { vm.selectTab(tab) }
                    }
                }
            }
        }
        if (s.tab == LibraryTab.DESCARGAS) {
            downloadsTab(s, vm, onPlay)
            return@LazyColumn
        }
        s.error?.let { err ->
            item { ErrorLine(err, vm::refresh, Modifier.padding(horizontal = 20.dp, vertical = 12.dp)) }
        }
        if (s.loading && s.error == null) {
            item { StatusLine("$ cargando biblioteca…", Modifier.padding(horizontal = 20.dp, vertical = 18.dp)) }
        }
        val rows = s.visible
        if (!s.loading && s.error == null && rows.isEmpty()) {
            item { StatusLine(s.tab.empty, Modifier.padding(horizontal = 20.dp, vertical = 18.dp)) }
        }
        items(rows, key = { it.id }) { entry ->
            LibraryRow(
                entry,
                Modifier.padding(horizontal = 20.dp),
                onOpen = { onOpen(entry.id, entry.title, Mode.of(entry.language, entry.mode)) },
                onActions = { vm.openSheet(entry.id) },
            )
        }
        item {
            Text(
                "Tu biblioteca se guarda en el teléfono. Desliza una fila a la izquierda para moverla a otra lista.",
                color = TextMuted, fontSize = 12.sp, lineHeight = 18.6.sp,
                modifier = Modifier.padding(start = 20.dp, end = 20.dp, top = 18.dp),
            )
        }
    }

    s.sheetEntry?.let { entry ->
        ActionsSheet(entry, s.confirmDelete, s.actionError, vm)
    }
}

/** Works with no network: everything here comes from the download index, not the library. */
private fun LazyListScope.downloadsTab(
    s: LibraryState, vm: LibraryViewModel, onPlay: (String, String, Mode, String) -> Unit,
) {
    val pad = Modifier.padding(horizontal = 20.dp)
    s.downloadActive?.let { a ->
        item(key = "active") {
            val label = DownloadKey.parse(a.id)?.let { "${a.title} · ep ${it.episode}" } ?: a.title
            PendingRow(label, "${a.percent.toInt().coerceIn(0, 100)}%", Cyan, pad) { vm.cancelDownload(a.id) }
        }
    }
    items(s.downloadQueue, key = { "q:" + it.key.id }) { q ->
        val label = "${q.title.ifBlank { q.key.seriesId }} · ep ${q.key.episode}"
        if (q.failed) {
            PendingRow(label, "falló", Yellow, pad, actionLabel = "reintentar") { vm.retryDownload(q.key.id) }
        } else {
            PendingRow(label, "en cola", TextMuted, pad) { vm.cancelDownload(q.key.id) }
        }
    }
    s.downloadMessage?.let { msg ->
        item(key = "msg") { Text("! $msg", color = Yellow, fontSize = 12.sp, modifier = pad.padding(vertical = 6.dp)) }
    }
    if (s.downloadGroups.isEmpty() && s.downloadActive == null && s.downloadQueue.isEmpty()) {
        item(key = "empty") { StatusLine(LibraryTab.DESCARGAS.empty, pad.padding(vertical = 18.dp)) }
    }
    items(s.downloadGroups, key = { "g:${it.seriesId}|${it.mode.name}" }) { g ->
        DownloadGroupRow(g, pad, onPlay = { ep -> onPlay(g.seriesId, g.title, g.mode, ep) }, vm = vm)
    }
    item(key = "note") {
        Text(
            "Las descargas se guardan solo dentro de animux y se ven sin conexión.",
            color = TextMuted, fontSize = 12.sp, lineHeight = 18.6.sp,
            modifier = Modifier.padding(start = 20.dp, end = 20.dp, top = 18.dp),
        )
    }
}

@Composable
private fun PendingRow(
    label: String, state: String, stateColor: Color, modifier: Modifier,
    actionLabel: String = "cancelar", onAction: () -> Unit,
) {
    Row(modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = TextPrimary, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        Text(state, color = stateColor, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 10.dp))
        Box(
            Modifier.heightIn(min = 48.dp).widthIn(min = 48.dp).clickable(role = Role.Button, onClick = onAction),
            contentAlignment = Alignment.CenterEnd,
        ) { Text(actionLabel, color = Yellow, fontSize = 12.sp) }
    }
}

@Composable
private fun DownloadGroupRow(g: DownloadGroup, modifier: Modifier, onPlay: (String) -> Unit, vm: LibraryViewModel) {
    var open by rememberSaveable(g.seriesId, g.mode) { mutableStateOf(false) }
    var confirm by remember(g.seriesId, g.mode) { mutableStateOf(false) }
    Column(modifier) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp).clickable(role = Role.Button) { open = !open; confirm = false },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(g.title, color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    "${g.mode.label} · ${g.episodes.size} eps · ${gigabytes(g.bytes)}",
                    color = TextMuted, fontSize = 12.sp,
                )
            }
            Text(if (open) "▴" else "▾", color = TextMuted, fontSize = 13.sp)
        }
        if (open) {
            g.episodes.forEach { ep ->
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        Modifier.weight(1f).heightIn(min = 48.dp).clickable(role = Role.Button) { onPlay(ep) }
                            .semantics { contentDescription = "Reproducir episodio $ep" },
                        contentAlignment = Alignment.CenterStart,
                    ) { Text("▶ ep $ep", color = TextSecondary, fontSize = 13.sp, modifier = Modifier.padding(start = 12.dp)) }
                    Box(
                        Modifier.heightIn(min = 48.dp).widthIn(min = 48.dp)
                            .clickable(role = Role.Button) { vm.deleteDownloadedEpisode(DownloadKey(g.seriesId, g.mode, ep).id) }
                            .semantics { contentDescription = "Borrar episodio $ep" },
                        contentAlignment = Alignment.CenterEnd,
                    ) { Text("borrar", color = TextMuted, fontSize = 12.sp) }
                }
            }
            if (confirm) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                    Text("borrar toda la serie?", color = TextPrimary, fontSize = 13.sp)
                    InlineAction("sí", MaterialErrorColor) { confirm = false; vm.deleteDownloadedSeries(g.seriesId, g.mode) }
                    InlineAction("no", TextSecondary) { confirm = false }
                }
            } else {
                SheetAction("borrar descargas de la serie", MaterialErrorColor) { confirm = true }
            }
        }
        HorizontalDivider(color = RowDivider)
    }
}

@Composable
private fun InlineAction(label: String, color: Color, onClick: () -> Unit) {
    Box(
        Modifier.widthIn(min = 48.dp).heightIn(min = 48.dp).clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Text(label, color = color, fontSize = 14.sp) }
}

@Composable
private fun TabPill(tab: LibraryTab, count: Int, selected: Boolean, onClick: () -> Unit) {
    val text = if (count > 0) "${tab.label} $count" else tab.label
    // 48 dp touch target around the 40 dp pill from the artboard.
    Box(
        Modifier.heightIn(min = 48.dp).clickable(role = Role.Tab, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier.height(40.dp)
                .background(if (selected) Accent else Color.Transparent, RoundedCornerShape(20.dp))
                .border(BorderStroke(1.dp, if (selected) Accent else Lines), RoundedCornerShape(20.dp))
                .padding(horizontal = 14.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text, color = if (selected) OnAccent else TextSecondary, fontSize = 13.sp,
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal, maxLines = 1,
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LibraryRow(entry: LibraryEntry, modifier: Modifier, onOpen: () -> Unit, onActions: () -> Unit) {
    val openSheet by rememberUpdatedState(onActions)
    val state = rememberSwipeToDismissBoxState(confirmValueChange = { target ->
        // Open the sheet and snap back: the row only leaves when the backend confirms.
        if (target == SwipeToDismissBoxValue.EndToStart) openSheet()
        false
    })
    SwipeToDismissBox(
        state = state,
        modifier = modifier,
        enableDismissFromStartToEnd = false,
        backgroundContent = {
            Box(Modifier.fillMaxSize().background(Surface).padding(end = 16.dp), contentAlignment = Alignment.CenterEnd) {
                Text("mover a…", color = Yellow, fontSize = 12.sp)
            }
        },
    ) {
        Column(Modifier.background(com.animux.app.ui.theme.Background)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(
                    Modifier.weight(1f).clickable(onClick = onOpen).padding(vertical = 14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    val seen = entry.watchedEpisodes.size
                    val total = entry.totalEpisodes?.takeIf { it > 0 }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Bottom) {
                        Text(
                            entry.title, color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold,
                            maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                        )
                        if (total != null) Text("$seen/$total", color = TextMuted, fontSize = 12.sp)
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        if (total != null) {
                            Text(blocks(seen, total), color = Accent, fontSize = 12.sp, letterSpacing = (-0.5).sp, maxLines = 1, softWrap = false)
                        } else {
                            Text(blocks(seen, null), color = TextMuted, fontSize = 12.sp)
                        }
                        Text(
                            (if (entry.favorite) "★ " else "") + Mode.of(entry.language, entry.mode).label,
                            color = TextMuted, fontSize = 12.sp,
                        )
                    }
                }
                Box(
                    Modifier.size(48.dp).clickable(role = Role.Button, onClick = onActions)
                        .semantics { contentDescription = "opciones de ${entry.title}" },
                    contentAlignment = Alignment.Center,
                ) { Text("⋯", color = TextSecondary, fontSize = 20.sp) }
            }
            HorizontalDivider(color = RowDivider)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ActionsSheet(entry: LibraryEntry, confirmDelete: Boolean, error: String?, vm: LibraryViewModel) {
    ModalBottomSheet(
        onDismissRequest = vm::closeSheet,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Surface,
    ) {
        Column(Modifier.navigationBarsPadding().padding(horizontal = 20.dp).padding(bottom = 16.dp)) {
            Text(entry.title, color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text("$ mover a…", color = Cyan, fontSize = 13.sp, modifier = Modifier.padding(top = 4.dp, bottom = 6.dp))
            MOVE_TARGETS.filter { it.status != entry.status }.forEach { t ->
                SheetAction(t.label, TextPrimary) { vm.move(t.status!!) }
            }
            HorizontalDivider(color = RowDivider)
            SheetAction(if (entry.favorite) "quitar favorito" else "marcar favorito", Accent) { vm.toggleFavorite() }
            SheetAction(
                if (confirmDelete) "toca otra vez para eliminar" else "eliminar de la biblioteca",
                MaterialErrorColor,
            ) { vm.remove() }
            error?.let { Text("✗ $it", color = MaterialErrorColor, fontSize = 13.sp, modifier = Modifier.padding(top = 8.dp)) }
        }
    }
}

private val MaterialErrorColor = Color(0xFFFF6B6B)

@Composable
private fun SheetAction(label: String, color: Color, onClick: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.CenterStart,
    ) { Text(label, color = color, fontSize = 14.sp) }
}
