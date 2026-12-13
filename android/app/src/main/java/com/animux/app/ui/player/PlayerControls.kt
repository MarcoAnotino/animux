package com.animux.app.ui.player

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.animux.app.data.ServerOption
import com.animux.app.ui.episodes.serverLabels
import com.animux.app.ui.home.clock
import com.animux.app.ui.theme.Accent
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Green
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.OnAccent
import com.animux.app.ui.theme.RowDivider
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextDim
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary
import com.animux.app.ui.theme.Yellow

private val Track = Color(0xFF2E2A38)
private val Loaded = Color(0xFF5A4F66)
val PanelBackground = Color(0xFF0D0B10)

/** Position bar with what is already loaded behind it; 48 dp tall to touch, drag or tap to seek. */
@Composable
fun SeekBar(positionS: Double, bufferedS: Double, durationS: Double, onSeek: (Double) -> Unit, modifier: Modifier = Modifier) {
    var dragFraction by remember { mutableStateOf<Float?>(null) }
    val known = durationS > 0
    val played = dragFraction ?: if (known) (positionS / durationS).toFloat().coerceIn(0f, 1f) else 0f
    val loaded = if (known) (bufferedS / durationS).toFloat().coerceIn(0f, 1f) else 0f
    Canvas(
        modifier.fillMaxWidth().height(48.dp)
            .semantics {
                contentDescription = "Posición del episodio"
                progressBarRangeInfo = ProgressBarRangeInfo(played, 0f..1f)
                setProgress { if (known) { onSeek(it.toDouble() * durationS); true } else false }
            }
            .pointerInput(known, durationS) {
                if (!known) return@pointerInput
                detectTapGestures { onSeek((it.x / size.width).coerceIn(0f, 1f).toDouble() * durationS) }
            }
            .pointerInput(known, durationS) {
                if (!known) return@pointerInput
                detectHorizontalDragGestures(
                    onDragStart = { dragFraction = (it.x / size.width).coerceIn(0f, 1f) },
                    onDragEnd = { dragFraction?.let { onSeek(it.toDouble() * durationS) }; dragFraction = null },
                    onDragCancel = { dragFraction = null },
                ) { change, _ -> dragFraction = (change.position.x / size.width).coerceIn(0f, 1f) }
            },
    ) {
        val h = 4.dp.toPx()
        val y = size.height / 2 - h / 2
        val r = CornerRadius(h / 2)
        drawRoundRect(Track, Offset(0f, y), Size(size.width, h), r)
        drawRoundRect(Loaded, Offset(0f, y), Size(size.width * loaded, h), r)
        drawRoundRect(Accent, Offset(0f, y), Size(size.width * played, h), r)
        val thumb = 8.dp.toPx()
        drawCircle(Accent, thumb, Offset((size.width * played).coerceIn(thumb, size.width - thumb), size.height / 2))
    }
}

@Composable
fun TimesRow(s: PlayerState, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(clock(s.positionS), color = TextMuted, fontSize = 12.sp)
        Text(
            if (s.durationS > 0) "cargado hasta ${clock(s.bufferedS)}" else "",
            color = TextDim, fontSize = 12.sp,
        )
        Text(if (s.durationS > 0) clock(s.durationS) else "--:--", color = TextMuted, fontSize = 12.sp)
    }
}

@Composable
fun TransportRow(s: PlayerState, vm: PlayerViewModel, modifier: Modifier = Modifier, showEpisodes: Boolean = true) {
    Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        if (showEpisodes) GlyphButton("Episodio anterior", enabled = s.previous != null, onClick = vm::previous) { c ->
            drawLine(c, p(6f, 5f), p(6f, 19f), sw(), StrokeCap.Round)
            drawPath(tri(18f, 5f, 9f, 12f, 18f, 19f), c, style = Stroke(sw()))
        }
        TextButton("-10s", "Retroceder 10 segundos", enabled = s.ready) { vm.seekBy(-10.0) }
        Box(
            Modifier.size(68.dp).background(if (s.ready) Accent else Lines, CircleShape)
                .clickable(enabled = s.ready, role = Role.Button, onClick = vm::togglePlay)
                .semantics { contentDescription = if (s.playing) "Pausar" else "Reproducir" },
            contentAlignment = Alignment.Center,
        ) {
            Canvas(Modifier.size(24.dp)) {
                if (s.playing) {
                    drawRect(OnAccent, p(7f, 5f), Size(u(4f), u(14f)))
                    drawRect(OnAccent, p(13f, 5f), Size(u(4f), u(14f)))
                } else drawPath(tri(7f, 5f, 19f, 12f, 7f, 19f), OnAccent)
            }
        }
        TextButton("+10s", "Adelantar 10 segundos", enabled = s.ready) { vm.seekBy(10.0) }
        if (showEpisodes) GlyphButton("Episodio siguiente", enabled = s.next != null, onClick = vm::next) { c ->
            drawLine(c, p(18f, 5f), p(18f, 19f), sw(), StrokeCap.Round)
            drawPath(tri(6f, 5f, 15f, 12f, 6f, 19f), c, style = Stroke(sw()))
        }
    }
}

@Composable
private fun TextButton(text: String, description: String, enabled: Boolean, onClick: () -> Unit) {
    Box(
        Modifier.size(52.dp).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { contentDescription = description },
        contentAlignment = Alignment.Center,
    ) { Text(text, color = if (enabled) TextSecondary else TextMuted, fontSize = 13.sp) }
}

@Composable
fun GlyphButton(description: String, enabled: Boolean = true, size: Int = 52, onClick: () -> Unit, icon: DrawScope.(Color) -> Unit) {
    val color = if (enabled) TextSecondary else Lines
    Box(
        Modifier.size(size.dp).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { contentDescription = description },
        contentAlignment = Alignment.Center,
    ) { Canvas(Modifier.size(22.dp)) { icon(color) } }
}

/** Fullscreen corners (enter) or inward corners (exit), on the 24-unit grid of the mockup. */
fun DrawScope.fullscreenIcon(c: Color, exit: Boolean) {
    val corners = if (!exit) listOf(
        listOf(4f, 9f, 4f, 4f, 9f, 4f), listOf(20f, 9f, 20f, 4f, 15f, 4f),
        listOf(4f, 15f, 4f, 20f, 9f, 20f), listOf(20f, 15f, 20f, 20f, 15f, 20f),
    ) else listOf(
        listOf(9f, 4f, 9f, 9f, 4f, 9f), listOf(15f, 4f, 15f, 9f, 20f, 9f),
        listOf(9f, 20f, 9f, 15f, 4f, 15f), listOf(15f, 20f, 15f, 15f, 20f, 15f),
    )
    corners.forEach { (x1, y1, x2, y2, x3, y3) ->
        val path = Path().apply { moveTo(u(x1), u(y1)); lineTo(u(x2), u(y2)); lineTo(u(x3), u(y3)) }
        drawPath(path, c, style = Stroke(sw()))
    }
}

private operator fun <T> List<T>.component6() = this[5]

fun DrawScope.u(v: Float) = v * size.width / 24f
private fun DrawScope.sw() = u(1.8f)
private fun DrawScope.p(x: Float, y: Float) = Offset(u(x), u(y))
private fun DrawScope.tri(x1: Float, y1: Float, x2: Float, y2: Float, x3: Float, y3: Float) =
    Path().apply { moveTo(u(x1), u(y1)); lineTo(u(x2), u(y2)); lineTo(u(x3), u(y3)); close() }

/** subs · audio · servidor, each a 48 dp dropdown. */
@Composable
fun MenusRow(s: PlayerState, vm: PlayerViewModel, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        val subsLabel = when {
            !s.hasSubtitles -> "subs —"
            s.subtitlesOn -> "subs ${s.subtitleLang}"
            else -> "subs off"
        }
        MenuButton(subsLabel, enabled = s.hasSubtitles, modifier = Modifier.weight(1f)) { close ->
            Item(if (s.subtitlesOn) "✓ subs ${s.subtitleLang}" else "subs ${s.subtitleLang}") {
                if (!s.subtitlesOn) vm.toggleSubtitles(); close()
            }
            Item(if (s.subtitlesOn) "sin subtítulos" else "✓ sin subtítulos") {
                if (s.subtitlesOn) vm.toggleSubtitles(); close()
            }
        }
        val audio = s.audio.firstOrNull { it.selected }?.label ?: "—"
        MenuButton("audio $audio", enabled = s.audio.size > 1, modifier = Modifier.weight(1f)) { close ->
            s.audio.forEach { t -> Item(if (t.selected) "✓ ${t.label}" else t.label) { vm.selectAudio(t.id); close() } }
        }
        MenuButton("servidor", enabled = s.ready || s.error != null, modifier = Modifier.weight(1f), onOpen = vm::openServers) { close ->
            ServerItems(s, onPick = { vm.selectServer(it); close() })
        }
    }
}

@Composable
private fun ServerItems(s: PlayerState, onPick: (String) -> Unit) {
    when {
        s.serversLoading -> Item("cargando servidores…", enabled = false) {}
        s.serversError != null -> Item("✗ ${s.serversError}", enabled = false) {}
        else -> {
            Item(if (s.server == AUTO) "✓ auto" else "auto") { onPick(AUTO) }
            val servers: List<ServerOption> = s.servers.orEmpty()
            serverLabels(servers).zip(servers).forEach { (label, o) ->
                Item(if (o.candidateId == s.server) "✓ $label" else label) { onPick(o.candidateId) }
            }
        }
    }
}

@Composable
private fun MenuButton(
    text: String, enabled: Boolean, modifier: Modifier, onOpen: () -> Unit = {},
    content: @Composable (close: () -> Unit) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        Box(
            Modifier.fillMaxWidth().height(48.dp).border(BorderStroke(1.dp, Lines), RoundedCornerShape(6.dp))
                .clickable(enabled = enabled, role = Role.Button) { onOpen(); open = true },
            contentAlignment = Alignment.Center,
        ) { Text(text, color = if (enabled) TextSecondary else TextMuted, fontSize = 12.sp, maxLines = 1) }
        DropdownMenu(open, { open = false }, containerColor = Surface, modifier = Modifier.border(BorderStroke(1.dp, Lines))) {
            content { open = false }
        }
    }
}

@Composable
private fun Item(text: String, enabled: Boolean = true, onClick: () -> Unit) =
    DropdownMenuItem(
        text = { Text(text, color = if (enabled) TextSecondary else TextMuted, fontSize = 13.sp) },
        onClick = onClick, enabled = enabled, modifier = Modifier.heightIn(min = 48.dp),
    )

@Composable
fun StatusPanel(s: PlayerState, modifier: Modifier = Modifier) {
    Column(
        modifier.fillMaxWidth().background(PanelBackground, RoundedCornerShape(8.dp))
            .border(BorderStroke(1.dp, RowDivider), RoundedCornerShape(8.dp))
            .padding(horizontal = 16.dp, vertical = 14.dp)
            .semantics { contentDescription = "Estado de la reproducción" },
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text("$ animux status", color = Cyan, fontSize = 12.sp)
        statusRows(s).forEach { row ->
            Text(
                buildAnnotatedString {
                    withStyle(SpanStyle(color = TextMuted)) { append(row.key.padEnd(8)) }
                    if (row.highlight.isNotEmpty()) withStyle(SpanStyle(color = Green)) { append(row.highlight) }
                    append(row.value)
                },
                color = TextPrimary, fontSize = 12.sp,
            )
        }
    }
}

@Composable
fun NextCard(s: PlayerState, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val next = s.next ?: return
    Row(
        modifier.fillMaxWidth().heightIn(min = 56.dp).background(Surface, RoundedCornerShape(8.dp))
            .border(BorderStroke(1.dp, Lines), RoundedCornerShape(8.dp))
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp),
        horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            buildAnnotatedString {
                withStyle(SpanStyle(color = TextMuted)) { append("siguiente") }
                append(" · ep $next")
            },
            color = TextPrimary, fontSize = 13.sp,
        )
        Text(
            when {
                s.nextLoading -> "ya cargando"
                s.nextReady -> "listo"
                else -> ""
            },
            color = if (s.nextReady && !s.nextLoading) Green else TextMuted, fontSize = 13.sp,
        )
    }
}

/** Terminal-style failure: what failed, and the two ways out (48 dp each). */
@Composable
fun ErrorPanel(s: PlayerState, onRetry: () -> Unit, onChangeSource: () -> Unit, modifier: Modifier = Modifier) {
    Column(
        modifier.fillMaxWidth().background(PanelBackground, RoundedCornerShape(8.dp))
            .border(BorderStroke(1.dp, RowDivider), RoundedCornerShape(8.dp)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text("$ animux play ${s.title} · ep ${s.episode} · ${s.mode.label}", color = Cyan, fontSize = 12.sp)
        Text("✗ ${s.error.orEmpty()}", color = androidx.compose.material3.MaterialTheme.colorScheme.error, fontSize = 13.sp)
        Text("prueba de nuevo o elige otra fuente", color = TextMuted, fontSize = 12.sp)
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ActionBox("reintentar", Yellow, Modifier.weight(1f), onRetry)
            ActionBox("cambiar fuente", TextSecondary, Modifier.weight(1f), onChangeSource)
        }
    }
}

@Composable
private fun ActionBox(text: String, color: Color, modifier: Modifier, onClick: () -> Unit) {
    Box(
        modifier.height(48.dp).border(BorderStroke(1.dp, Lines), RoundedCornerShape(6.dp))
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Text(text, color = color, fontSize = 14.sp, fontWeight = FontWeight.Bold) }
}
