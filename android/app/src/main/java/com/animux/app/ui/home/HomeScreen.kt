package com.animux.app.ui.home

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import coil3.compose.AsyncImage
import com.animux.app.data.FeedTitle
import com.animux.app.data.LatestEpisode
import com.animux.app.data.UpcomingTitle
import com.animux.app.ui.theme.CoverPlaceholder
import com.animux.app.ui.theme.Yellow
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.animux.app.data.LibraryEntry
import com.animux.app.ui.ContinuePoint
import com.animux.app.data.Mode
import com.animux.app.ui.ErrorLine
import com.animux.app.ui.StatusLine
import com.animux.app.ui.theme.Accent
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Green
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.OnAccent
import com.animux.app.ui.theme.RowDivider
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary

private val LOGO = listOf(
    " █████╗ ███╗   ██╗██╗███╗   ███╗██╗   ██╗██╗  ██╗",
    "██╔══██╗████╗  ██║██║████╗ ████║██║   ██║╚██╗██╔╝",
    "███████║██╔██╗ ██║██║██╔████╔██║██║   ██║ ╚███╔╝ ",
    "██╔══██║██║╚██╗██║██║██║╚██╔╝██║██║   ██║ ██╔██╗ ",
    "██║  ██║██║ ╚████║██║██║ ╚═╝ ██║╚██████╔╝██╔╝ ██╗",
    "╚═╝  ╚═╝╚═╝  ╚═══╝╚═╝╚═╝     ╚═╝ ╚═════╝ ╚═╝  ╚═╝",
).joinToString("\n")

@Composable
fun HomeScreen(
    vm: HomeViewModel,
    onSearch: () -> Unit,
    onOpen: (id: String, title: String, mode: Mode) -> Unit,
    onPlay: (id: String, episode: String, title: String, mode: Mode) -> Unit,
    onSearchTitle: (title: String) -> Unit,
    onLibrary: () -> Unit,
) {
    val state by vm.state.collectAsStateWithLifecycle()
    // Playback elsewhere changes the library: reload whenever Inicio comes back.
    LifecycleStartEffect(vm) { vm.refresh(); onStopOrDispose { } }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = androidx.compose.foundation.layout.PaddingValues(top = 28.dp, bottom = 16.dp)) {
        item {
            Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        LOGO, color = Accent, fontSize = 9.6.sp, lineHeight = 9.6.sp, softWrap = false,
                        fontWeight = FontWeight.Normal,
                    )
                    Text("night signal · anime en tu bolsillo", color = TextMuted, fontSize = 12.sp)
                }
                SearchField(onSearch)
                ModeChips(state.mode, vm::setMode)
            }
        }
        state.error?.let { err ->
            item { ErrorLine(err, vm::refresh, Modifier.padding(horizontal = 20.dp, vertical = 20.dp)) }
        }
        if (state.loading && state.error == null && state.history.isEmpty() && state.continueEntry == null) {
            item { StatusLine("$ cargando biblioteca…", Modifier.padding(horizontal = 20.dp, vertical = 20.dp)) }
        }
        state.continueEntry?.let { entry ->
            item {
                Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 26.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Heading("$ continuar")
                    ContinueCard(entry, state.continuePoint, state.continueCover) { onOpen(entry.id, entry.title, Mode.of(entry.language, entry.mode)) }
                }
            }
        }
        val feed = state.feed
        if (feed.latest.isNotEmpty()) {
            item(key = "latest") {
                val source = feed.latest.first().id.substringBefore(':')
                Section("$ últimos episodios", "${state.mode.label} · $source") {
                    LazyRow(contentPadding = PaddingValues(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        items(feed.latest, key = { it.id + "#" + it.episode }) { ep ->
                            LatestCard(ep) { onPlay(ep.id, ep.episode, ep.title, state.mode) }
                        }
                    }
                }
            }
        }
        if (feed.airing.isNotEmpty()) {
            item(key = "airing") {
                Section("$ en emisión", "anilist") {
                    LazyRow(contentPadding = PaddingValues(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        items(feed.airing, key = { it.title }) { t -> AiringCard(t) { onSearchTitle(t.title) } }
                    }
                }
            }
        }
        if (feed.trending.isNotEmpty()) {
            item(key = "trending") {
                Section("$ tendencias", "esta semana · anilist") {
                    Column(Modifier.padding(horizontal = 20.dp)) {
                        feed.trending.forEachIndexed { i, t -> TrendingLine(i, t) { onSearchTitle(t.title) } }
                    }
                }
            }
        }
        if (feed.upcoming.isNotEmpty()) {
            item(key = "upcoming") {
                Section("$ próximos estrenos", null) {
                    Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        feed.upcoming.forEach { u -> UpcomingLine(u) { onSearchTitle(u.title) } }
                    }
                }
            }
        }
        if (state.history.isNotEmpty()) {
            item {
                Row(
                    Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, top = 26.dp),
                    horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically,
                ) {
                    Heading("$ historial")
                    Box(
                        Modifier.heightIn(min = 48.dp).clickable(role = Role.Button, onClick = onLibrary).padding(horizontal = 12.dp),
                        contentAlignment = Alignment.Center,
                    ) { Text("biblioteca ›", color = Accent, fontSize = 12.sp) }
                }
            }
            items(state.history, key = { it.id }) { row ->
                HistoryLine(row, Modifier.padding(horizontal = 20.dp)) { onOpen(row.id, row.title, row.mode) }
            }
        }
        if (!state.loading && state.error == null && state.history.isEmpty() && state.continueEntry == null) {
            item { StatusLine("$ aún no has visto nada · busca un anime", Modifier.padding(horizontal = 20.dp, vertical = 26.dp)) }
        }
    }
}

@Composable
private fun Heading(text: String, modifier: Modifier = Modifier) =
    Text(text, color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium, modifier = modifier)

@Composable
private fun SearchField(onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().height(52.dp)
            .border(BorderStroke(1.dp, Lines), RoundedCornerShape(6.dp))
            .background(Surface, RoundedCornerShape(6.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("❯", color = Accent, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        Text("buscar anime", color = TextMuted, fontSize = 15.sp)
        Box(Modifier.width(9.dp).height(18.dp).background(Accent))
    }
}

@Composable
internal fun ModeChips(current: Mode, onSelect: (Mode) -> Unit) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Mode.entries.forEach { mode ->
            val on = mode == current
            Box(
                Modifier.weight(1f).height(48.dp)
                    .background(if (on) Accent else Color.Transparent, RoundedCornerShape(6.dp))
                    .border(BorderStroke(1.dp, if (on) Accent else Lines), RoundedCornerShape(6.dp))
                    .clickable(role = Role.RadioButton) { onSelect(mode) },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    mode.label, color = if (on) OnAccent else TextSecondary, fontSize = 13.sp,
                    fontWeight = if (on) FontWeight.Bold else FontWeight.Normal, maxLines = 1,
                )
            }
        }
    }
}

private const val BAR_CELLS = 23

internal fun progressBar(position: Double, duration: Double): String {
    val ratio = if (duration > 0) (position / duration).coerceIn(0.0, 1.0) else 0.0
    val filled = Math.round(ratio * BAR_CELLS).toInt()
    return "█".repeat(filled) + "░".repeat(BAR_CELLS - filled)
}

internal fun clock(seconds: Double): String {
    val s = seconds.toLong().coerceAtLeast(0)
    return "%02d:%02d".format(s / 60, s % 60)
}

@Composable
private fun ContinueCard(entry: LibraryEntry, point: ContinuePoint?, cover: String?, onClick: () -> Unit) {
    val last = entry.resume ?: return
    // An unfinished resume shows its bar and time; a finished one points at the next episode (or,
    // when that is not knowable without the list, just the show) with no time.
    val resume = point?.resume
    val episode = point?.episode
    val mode = Mode.of(entry.language, entry.mode)
    Column(
        Modifier.fillMaxWidth().border(BorderStroke(1.dp, Lines), RoundedCornerShape(8.dp))
            .background(Surface, RoundedCornerShape(8.dp)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Cover(cover, Modifier.width(68.dp).height(96.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Bottom) {
            Text(entry.title, color = TextPrimary, fontSize = 17.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            if (episode != null) Text(
                "ep $episode" + (entry.totalEpisodes?.let { " / $it" } ?: ""),
                color = TextMuted, fontSize = 12.sp, maxLines = 1,
            )
        }
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (resume != null) {
                Text(progressBar(resume.positionS, resume.durationS), color = Accent, fontSize = 13.sp, letterSpacing = (-0.5).sp, softWrap = false)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(
                    when {
                        resume != null -> "${clock(resume.positionS)} de ${clock(resume.durationS)}"
                        episode != null -> "ep ${last.episode} visto · sigue el $episode"
                        else -> "ep ${last.episode} visto"
                    },
                    color = TextMuted, fontSize = 12.sp,
                )
                Text(mode.label, color = TextMuted, fontSize = 12.sp)
            }
        }
        }
        }
        Box(
            Modifier.fillMaxWidth().height(48.dp).background(Accent, RoundedCornerShape(6.dp))
                .clickable(role = Role.Button, onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Text("seguir viendo", color = OnAccent, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun HistoryLine(row: HistoryRow, modifier: Modifier, onClick: () -> Unit) {
    Column(modifier) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable(role = Role.Button, onClick = onClick),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(row.title, color = TextPrimary, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            val label = if (row.total != null && row.total > 0) "${row.watched}/${row.total}" else "${row.watched}"
            Text(
                if (row.complete) "$label ✓" else label,
                color = if (row.complete) Green else TextMuted, fontSize = 12.sp, maxLines = 1,
            )
        }
        HorizontalDivider(color = RowDivider)
    }
}

@Composable
private fun Section(title: String, trailing: String?, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 26.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp),
            horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically,
        ) {
            Heading(title)
            if (trailing != null) Text(trailing, color = TextMuted, fontSize = 11.sp, maxLines = 1)
        }
        content()
    }
}

/** A cover image; the title is always shown as text next to it, so the image itself is decorative. */
@Composable
private fun Cover(url: String?, modifier: Modifier) {
    Box(modifier.clip(RoundedCornerShape(6.dp)).background(CoverPlaceholder)) {
        if (!url.isNullOrEmpty()) {
            AsyncImage(model = url, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.matchParentSize())
        }
    }
}

@Composable
private fun Badge(text: String, color: Color, background: Color, modifier: Modifier) =
    Text(
        text, color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold, maxLines = 1,
        modifier = modifier.background(background, RoundedCornerShape(3.dp)).padding(horizontal = 6.dp, vertical = 2.dp),
    )

@Composable
private fun LatestCard(ep: LatestEpisode, onClick: () -> Unit) {
    Column(
        Modifier.width(212.dp).clickable(role = Role.Button, onClickLabel = "reproducir", onClick = onClick),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(Modifier.width(212.dp).height(120.dp)) {
            Cover(ep.image, Modifier.matchParentSize())
            Badge("ep ${ep.episode}", Accent, com.animux.app.ui.theme.Background, Modifier.align(Alignment.TopStart).padding(8.dp))
            if (ep.fresh) Badge("nuevo", OnAccent, Green, Modifier.align(Alignment.TopEnd).padding(8.dp))
            Box(
                Modifier.align(Alignment.Center).size(40.dp).clip(CircleShape).background(Color(0xBF131118)),
                contentAlignment = Alignment.Center,
            ) { Text("▶", color = TextPrimary, fontSize = 14.sp) }
        }
        Text(ep.title, color = TextPrimary, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun AiringCard(t: FeedTitle, onClick: () -> Unit) {
    Column(
        Modifier.width(116.dp).clickable(role = Role.Button, onClickLabel = "buscar", onClick = onClick),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(Modifier.width(116.dp).height(164.dp)) {
            Cover(t.image, Modifier.matchParentSize())
            if (t.note.isNotEmpty()) Badge(t.note, Yellow, com.animux.app.ui.theme.Background, Modifier.align(Alignment.BottomStart).padding(6.dp))
        }
        Text(t.title, color = TextPrimary, fontSize = 12.sp, lineHeight = 16.sp, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.height(32.dp))
    }
}

@Composable
private fun TrendingLine(index: Int, t: FeedTitle, onClick: () -> Unit) {
    Column {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button, onClickLabel = "buscar", onClick = onClick),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                "%02d".format(index + 1), color = if (index < 3) Accent else TextMuted,
                fontSize = 18.sp, fontWeight = FontWeight.Bold, modifier = Modifier.width(30.dp),
            )
            Text(t.title, color = TextPrimary, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            if (t.note.isNotEmpty()) Text(t.note, color = TextMuted, fontSize = 11.sp, maxLines = 1)
        }
        HorizontalDivider(color = RowDivider)
    }
}

@Composable
private fun UpcomingLine(u: UpcomingTitle, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp)
            .border(BorderStroke(1.dp, Lines), RoundedCornerShape(8.dp))
            .background(Surface, RoundedCornerShape(8.dp))
            .clickable(role = Role.Button, onClickLabel = "buscar", onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column(Modifier.width(40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(u.day, color = Yellow, fontSize = 18.sp, fontWeight = FontWeight.Bold, lineHeight = 20.sp)
            Text(u.month, color = Yellow, fontSize = 11.sp)
        }
        Text(u.title, color = TextPrimary, fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        Text("›", color = TextMuted, fontSize = 16.sp)
    }
}
