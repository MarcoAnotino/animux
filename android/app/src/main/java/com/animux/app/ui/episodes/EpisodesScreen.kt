package com.animux.app.ui.episodes

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.animux.app.ui.ErrorLine
import com.animux.app.ui.StatusLine
import com.animux.app.ui.home.clock
import com.animux.app.ui.theme.Accent
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Green
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.OnAccent
import com.animux.app.ui.theme.SelectedRow
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary

private val WatchedText = Color(0xFF8A839A) // 4.8:1 on Surface
private val FullSpan = GridItemSpan(6)

@Composable
fun EpisodesScreen(
    vm: EpisodesViewModel,
    onBack: () -> Unit,
    onPlay: (episode: String, source: String, server: String) -> Unit,
) {
    val s by vm.state.collectAsStateWithLifecycle()
    // Playback changes the library entry: reload it whenever this screen returns.
    LifecycleStartEffect(vm) { vm.refresh(); onStopOrDispose { } }

    LazyVerticalGrid(
        columns = GridCells.Fixed(6),
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 24.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        full {
            Row(
                Modifier.heightIn(min = 48.dp).clickable(role = Role.Button, onClick = onBack),
                verticalAlignment = Alignment.CenterVertically,
            ) { Text("‹ buscar", color = TextMuted, fontSize = 13.sp) }
        }
        full {
            Text(s.title, color = TextPrimary, fontSize = 22.sp, lineHeight = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 8.dp))
        }
        full {
            val count = if (s.loading) "…" else "${s.episodes.size} episodios"
            Text("$count · ${s.mode.label} · ${s.watchedCount} vistos", color = TextMuted, fontSize = 12.sp, modifier = Modifier.padding(top = 2.dp, bottom = 8.dp))
        }
        full {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Dropdown("fuente", s.selectedSourceLabel, Modifier.weight(1f), vm::openSources) { close ->
                    when {
                        s.sourcesLoading -> StatusLine("$ probando fuentes…", Modifier.padding(16.dp))
                        s.sourcesError != null -> ErrorLine(s.sourcesError!!, vm::openSources, Modifier.padding(12.dp))
                        else -> {
                            Item("auto") { vm.selectSource("auto", "auto"); close() }
                            s.sources.orEmpty().forEach { o ->
                                Item(listOf(o.label, o.status).filter { it.isNotEmpty() }.joinToString(" · ")) {
                                    vm.selectSource(o.sourceId, o.label); close()
                                }
                            }
                        }
                    }
                }
                Dropdown("calidad", s.selectedServerLabel, Modifier.weight(1f), vm::openServers) { close ->
                    when {
                        s.serversLoading -> StatusLine("$ probando servidores…", Modifier.padding(16.dp))
                        s.serversError != null -> ErrorLine(s.serversError!!, vm::openServers, Modifier.padding(12.dp))
                        else -> {
                            Item("auto") { vm.selectServer("auto", "auto"); close() }
                            val servers = s.servers.orEmpty()
                            serverLabels(servers).forEachIndexed { i, label ->
                                Item(label) { vm.selectServer(servers[i].candidateId, label); close() }
                            }
                        }
                    }
                }
            }
        }
        full { Text(s.cdnLine, color = if (s.cdnLine.endsWith("sin medir")) TextMuted else Green, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp)) }
        s.libraryError?.let { err -> full { ErrorLine("biblioteca: $err", vm::refresh, Modifier.padding(top = 8.dp)) } }
        full { Text("$ episodios", color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(top = 14.dp, bottom = 4.dp)) }

        when {
            s.error != null -> full { ErrorLine(s.error!!, vm::retry) }
            s.loading -> full { StatusLine(s.status) }
            s.episodes.isEmpty() -> full { StatusLine("$ sin episodios · cambia de fuente") }
            else -> items(s.episodes, key = { it.number }) { cell ->
                Cell(cell) { onPlay(cell.number, s.selectedSource, s.selectedServer) }
            }
        }

        full {
            Row(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                Legend(WatchedText, "visto"); Legend(Accent, "a medias"); Legend(TextPrimary, "sin ver")
            }
        }
        val target = s.seguir
        if (target != null) full {
            val resume = s.entry?.resume?.takeIf { it.episode == target }
            Box(
                Modifier.padding(top = 16.dp).fillMaxWidth().height(52.dp).background(Accent, RoundedCornerShape(6.dp))
                    .clickable(role = Role.Button) { onPlay(target, s.selectedSource, s.selectedServer) },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "▶ seguir ep $target" + (resume?.let { " · ${clock(it.positionS)}" } ?: ""),
                    color = OnAccent, fontSize = 15.sp, fontWeight = FontWeight.Bold,
                )
            }
        }
        full {
            Row(Modifier.padding(top = 4.dp).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                val later = s.entry?.status == "watch_later"
                val fav = s.entry?.favorite == true
                ActionButton(if (later) "✓ ver después" else "+ ver después", later, Modifier.weight(1f), vm::watchLater)
                ActionButton(if (fav) "♥ favorito ✓" else "♥ favorito", fav, Modifier.weight(1f), vm::toggleFavorite)
            }
        }
        s.actionError?.let { err -> full { Text("✗ $err", color = com.animux.app.ui.theme.Yellow, fontSize = 12.sp) } }
    }
}

private fun LazyGridScope.full(content: @Composable () -> Unit) =
    item(span = { FullSpan }) { content() }

@Composable
private fun Cell(cell: EpisodeCell, onClick: () -> Unit) {
    val (bg, fg, border, weight) = when (cell.state) {
        CellState.WATCHED -> Quad(Surface, WatchedText, Surface, FontWeight.Normal)
        CellState.PARTIAL -> Quad(SelectedRow, Accent, Accent, FontWeight.Bold)
        CellState.NEW -> Quad(Color.Transparent, TextPrimary, Lines, FontWeight.Normal)
    }
    val label = "Episodio ${cell.number}" + when (cell.state) {
        CellState.WATCHED -> ", visto"; CellState.PARTIAL -> ", a medias"; CellState.NEW -> ""
    }
    Box(
        Modifier.heightIn(min = 48.dp).background(bg, RoundedCornerShape(6.dp))
            .border(BorderStroke(1.dp, border), RoundedCornerShape(6.dp))
            .semantics { contentDescription = label }
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Text(cell.number, color = fg, fontSize = 14.sp, fontWeight = weight, maxLines = 1, overflow = TextOverflow.Clip) }
}

private data class Quad(val bg: Color, val fg: Color, val border: Color, val weight: FontWeight)

@Composable
private fun Legend(color: Color, text: String) =
    Text(
        androidx.compose.ui.text.buildAnnotatedString {
            withStyle(androidx.compose.ui.text.SpanStyle(color = color)) { append("■") }
            append(" $text")
        },
        color = TextMuted, fontSize = 11.sp,
    )

@Composable
private fun Dropdown(
    label: String, value: String, modifier: Modifier, onOpen: () -> Unit,
    content: @Composable (close: () -> Unit) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        Row(
            Modifier.fillMaxWidth().height(48.dp).background(Surface, RoundedCornerShape(6.dp))
                .border(BorderStroke(1.dp, Lines), RoundedCornerShape(6.dp))
                .clickable(role = Role.DropdownList) { open = true; onOpen() }
                .padding(horizontal = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                androidx.compose.ui.text.buildAnnotatedString {
                    withStyle(androidx.compose.ui.text.SpanStyle(color = TextMuted)) { append(label) }
                    append(" $value")
                },
                color = TextPrimary, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
            )
            Text("▾", color = TextMuted, fontSize = 13.sp)
        }
        DropdownMenu(open, { open = false }, containerColor = Surface, modifier = Modifier.border(BorderStroke(1.dp, Lines))) {
            content { open = false }
        }
    }
}

@Composable
private fun Item(text: String, onClick: () -> Unit) =
    DropdownMenuItem(
        text = { Text(text, color = TextSecondary, fontSize = 13.sp) },
        onClick = onClick, modifier = Modifier.heightIn(min = 48.dp),
    )

@Composable
private fun ActionButton(text: String, on: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Box(
        modifier.height(48.dp).border(BorderStroke(1.dp, if (on) Accent else Lines), RoundedCornerShape(6.dp))
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Text(text, color = if (on) Accent else TextSecondary, fontSize = 13.sp) }
}
