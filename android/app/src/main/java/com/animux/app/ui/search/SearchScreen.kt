package com.animux.app.ui.search

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.foundation.layout.imePadding
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.remember
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil3.compose.AsyncImage
import com.animux.app.data.Mode
import com.animux.app.data.SearchItem
import com.animux.app.ui.ErrorLine
import com.animux.app.ui.StatusLine
import com.animux.app.ui.theme.Accent
import com.animux.app.ui.theme.CoverPlaceholder
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.Green
import com.animux.app.ui.theme.JetBrainsMono
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.SelectedRow
import com.animux.app.ui.theme.Surface
import com.animux.app.ui.theme.TextDim
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextPrimary
import com.animux.app.ui.theme.TextSecondary

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun SearchScreen(
    vm: SearchViewModel,
    onOpen: (id: String, title: String, mode: Mode) -> Unit,
    /** False when Inicio hands over a title: the keyboard would cover its results. */
    autoFocus: Boolean = true,
) {
    val state by vm.state.collectAsStateWithLifecycle()
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { if (autoFocus && state.query.isEmpty()) focus.requestFocus() }

    fun open(item: SearchItem) {
        vm.commitRecent()
        onOpen(item.id, item.title, state.mode)
    }

    val focusManager = LocalFocusManager.current
    Column(Modifier.fillMaxSize().imePadding()) {
        Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            // Tapping the status line cycles sub es -> sub en -> dub es -> dub en.
            Row(
                Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button) {
                    vm.setMode(Mode.entries[(state.mode.ordinal + 1) % Mode.entries.size])
                },
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(state.status, color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                Text("⇄", color = TextMuted, fontSize = 14.sp)
            }
            Row(
                Modifier.fillMaxWidth().height(52.dp)
                    .border(BorderStroke(1.dp, Accent), RoundedCornerShape(6.dp))
                    .background(Surface, RoundedCornerShape(6.dp)).padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text("❯", color = Accent, fontSize = 15.sp, fontWeight = FontWeight.Bold)
                BasicTextField(
                    value = state.query,
                    onValueChange = { vm.onQuery(it) },
                    singleLine = true,
                    textStyle = TextStyle(fontFamily = JetBrainsMono, fontSize = 15.sp, color = TextPrimary),
                    cursorBrush = SolidColor(Accent),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { vm.onQuery(state.query, immediate = true); vm.commitRecent() }),
                    modifier = Modifier.weight(1f).focusRequester(focus),
                    decorationBox = { inner ->
                        Box {
                            if (state.query.isEmpty()) Text("buscar anime", color = TextMuted, fontSize = 15.sp)
                            inner()
                        }
                    },
                )
                Text("${if (state.results.isEmpty()) 0 else state.selected + 1}/${state.results.size}", color = TextMuted, fontSize = 12.sp)
            }
        }
        state.error?.let { err ->
            ErrorLine(err, vm::retry, Modifier.padding(horizontal = 20.dp, vertical = 14.dp))
        }
        if (state.error == null && state.searched && !state.searching && state.results.isEmpty()) {
            StatusLine("sin resultados · prueba otra búsqueda", Modifier.padding(horizontal = 20.dp, vertical = 14.dp))
        }
        // Results scroll in the space left over; preview stays pinned below them.
        LazyColumn(Modifier.weight(1f, fill = false).padding(top = 14.dp), contentPadding = PaddingValues(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            itemsIndexed(state.results, key = { _, it -> it.id + it.extractor }) { index, item ->
                ResultRow(
                    item, state.query, index == state.selected, modifier = Modifier,
                    onSelect = { focusManager.clearFocus(); vm.select(index) }, onOpen = { open(item) },
                )
            }
        }
        state.results.getOrNull(state.selected)?.let { item ->
            Preview(item, state.details?.coverUrl, state.details?.synopsis, state.watchedUpTo, state.preview, state.previewError, vm::retryPreview)
        }
        if (state.recents.isNotEmpty() && state.results.isEmpty()) {
            Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("$ recientes", color = Cyan, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    state.recents.forEach { r ->
                        Box(
                            Modifier.height(48.dp).clip(RoundedCornerShape(24.dp))
                                .border(BorderStroke(1.dp, Lines), RoundedCornerShape(24.dp))
                                .clickable(role = Role.Button) { vm.onQuery(r, immediate = true) }
                                .padding(horizontal = 14.dp),
                            contentAlignment = Alignment.Center,
                        ) { Text(r, color = TextSecondary, fontSize = 13.sp, maxLines = 1) }
                    }
                }
            }
        }
    }
}

private fun highlighted(query: String, title: String): AnnotatedString = buildAnnotatedString {
    append(title)
    highlight(query, title).forEach { addStyle(SpanStyle(color = Accent), it.first, it.last + 1) }
}

@Composable
private fun ResultRow(
    item: SearchItem, query: String, selected: Boolean, modifier: Modifier,
    onSelect: () -> Unit, onOpen: () -> Unit,
) {
    Row(
        modifier.fillMaxWidth().heightIn(min = 60.dp)
            .background(if (selected) SelectedRow else Color.Transparent, RoundedCornerShape(6.dp))
            .clickable(role = Role.Button, onClick = onOpen),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // The gutter selects a row for the preview without opening it.
        Box(
            Modifier.width(48.dp).heightIn(min = 60.dp).clickable(onClick = onSelect),
            contentAlignment = Alignment.Center,
        ) {
            Text("▌", color = if (selected) Accent else Color.Transparent, fontSize = 15.sp, fontWeight = FontWeight.Bold)
        }
        Column(Modifier.weight(1f).padding(end = 10.dp, top = 8.dp, bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                highlighted(query, item.title), color = TextPrimary, fontSize = 15.sp,
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
            val eps = if (item.totalEpisodes > 0) "${item.totalEpisodes} eps" else "? eps"
            Text("$eps · ${item.extractor}", color = if (selected) TextDim else TextMuted, fontSize = 12.sp)
        }
    }
}

@Composable
private fun Preview(
    item: SearchItem, coverUrl: String?, synopsis: String?, watchedUpTo: String?,
    status: PreviewStatus, error: String?, onRetry: () -> Unit,
) {
    Row(
        Modifier.padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 12.dp).fillMaxWidth().height(androidx.compose.foundation.layout.IntrinsicSize.Min)
            .border(BorderStroke(1.dp, Lines), RoundedCornerShape(8.dp)).clip(RoundedCornerShape(8.dp)),
    ) {
        Box(Modifier.width(112.dp).heightIn(min = 168.dp).fillMaxHeight().background(CoverPlaceholder)) {
            if (!coverUrl.isNullOrEmpty()) {
                AsyncImage(
                    model = coverUrl, contentDescription = item.title,
                    contentScale = ContentScale.Crop, modifier = Modifier.matchParentSize(),
                )
            }
        }
        Column(Modifier.weight(1f).padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(item.title, color = TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            when (status) {
                PreviewStatus.FAILED -> ErrorLine(error ?: "detalles no disponibles", onRetry)
                PreviewStatus.LOADING -> StatusLine("$ cargando sinopsis…")
                PreviewStatus.LOADED -> Text(
                    synopsis?.takeIf { it.isNotBlank() } ?: "sin sinopsis",
                    color = TextDim, fontSize = 12.sp, lineHeight = 18.6.sp, maxLines = 7, overflow = TextOverflow.Ellipsis,
                )
            }
            watchedUpTo?.let { Text("visto hasta el ep $it", color = Green, fontSize = 12.sp) }
        }
    }
}
