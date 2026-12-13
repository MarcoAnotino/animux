package com.animux.app.ui.player

import android.app.Activity
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import android.provider.Settings
import android.view.OrientationEventListener
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import android.os.SystemClock
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.input.pointer.pointerInput
import com.animux.app.ui.theme.Cyan
import com.animux.app.ui.theme.TextPrimary
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.Canvas
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.app.PictureInPictureModeChangedInfo
import androidx.core.util.Consumer
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.ui.PlayerView
import com.animux.app.ui.theme.Background
import com.animux.app.ui.theme.Green
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.TextSecondary
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow

/** Implemented by the activity: PiP is allowed only while something plays. */
interface PipHost {
    fun setPipEnabled(enabled: Boolean)
}

private val VideoBlack = Color(0xFF050407)
private val Scrim = Color(0xB3131118)

@Composable
fun PlayerScreen(vm: PlayerViewModel, player: StateFlow<Player?>, onBack: () -> Unit, onChangeSource: () -> Unit) {
    val s by vm.state.collectAsStateWithLifecycle()
    val exo by player.collectAsState()
    val activity = LocalActivity.current
    val view = LocalView.current
    val inPip = rememberInPip(activity)
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    val rotation = remember(activity) { OrientationLock(activity) }

    // onStop (not PiP: in PiP the activity is only paused) saves, releases and stops the proxy; onStart reopens.
    LifecycleStartEffect(vm) {
        vm.onStart()
        onStopOrDispose { vm.onStop() }
    }
    LaunchedEffect(s.ready) {
        if (!s.ready) return@LaunchedEffect
        while (true) { vm.sample(); delay(500) }
    }
    DisposableEffect(s.playing) {
        view.keepScreenOn = s.playing
        (activity as? PipHost)?.setPipEnabled(s.playing)
        onDispose {
            view.keepScreenOn = false
            (activity as? PipHost)?.setPipEnabled(false)
        }
    }
    DisposableEffect(landscape, activity) {
        val controller = activity?.window?.let { WindowCompat.getInsetsController(it, view) }
        if (landscape) {
            controller?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            controller?.hide(WindowInsetsCompat.Type.systemBars())
        } else controller?.show(WindowInsetsCompat.Type.systemBars())
        onDispose { controller?.show(WindowInsetsCompat.Type.systemBars()) }
    }
    DisposableEffect(rotation) { onDispose { rotation.release() } }
    BackHandler(enabled = landscape && !inPip) { rotation.portrait() }

    when {
        inPip -> VideoSurface(exo, Modifier.fillMaxSize().background(VideoBlack))
        landscape -> Fullscreen(s, vm, exo, onBack, onChangeSource, onExit = rotation::portrait)
        else -> Portrait(s, vm, exo, onBack, onChangeSource, onFullscreen = rotation::landscape)
    }
}

@Composable
private fun Portrait(
    s: PlayerState, vm: PlayerViewModel, exo: Player?,
    onBack: () -> Unit, onChangeSource: () -> Unit, onFullscreen: () -> Unit,
) {
    Column(Modifier.fillMaxSize().background(Background).verticalScroll(rememberScrollState())) {
        Header(s, onBack, Modifier.padding(start = 20.dp, end = 20.dp, top = 8.dp, bottom = 8.dp))
        // Portrait has no controls to hide: a single tap does nothing, a double tap seeks.
        TapSeekBox(vm, onToggle = {}, Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(VideoBlack)) {
            VideoSurface(exo, Modifier.fillMaxSize())
            LoadingLine(s, Modifier.align(Alignment.Center))
            FullscreenButton(exit = false, onFullscreen, Modifier.align(Alignment.BottomEnd).padding(6.dp))
        }
        if (s.error != null) {
            ErrorPanel(s, vm::retry, onChangeSource, Modifier.padding(start = 20.dp, end = 20.dp, top = 18.dp))
        } else Column(Modifier.padding(horizontal = 20.dp)) {
            SeekBar(s.positionS, s.bufferedS, s.durationS, vm::seekTo, Modifier.padding(top = 2.dp))
            TimesRow(s)
            TransportRow(s, vm, Modifier.padding(top = 10.dp))
            MenusRow(s, vm, Modifier.padding(top = 14.dp))
            StatusPanel(s, Modifier.padding(top = 18.dp))
            NextCard(s, vm::next, Modifier.padding(top = 14.dp, bottom = 20.dp))
        }
    }
}

@Composable
private fun Fullscreen(
    s: PlayerState, vm: PlayerViewModel, exo: Player?,
    onBack: () -> Unit, onChangeSource: () -> Unit, onExit: () -> Unit,
) {
    var controls by remember { mutableStateOf(true) }
    LaunchedEffect(controls, s.playing) {
        if (controls && s.playing) { delay(3_000); controls = false }
    }
    TapSeekBox(vm, onToggle = { controls = !controls }, Modifier.fillMaxSize().background(VideoBlack)) {
        VideoSurface(exo, Modifier.fillMaxSize())
        LoadingLine(s, Modifier.align(Alignment.Center))
        if (s.error != null) {
            ErrorPanel(s, vm::retry, onChangeSource, Modifier.align(Alignment.Center).widthIn(max = 480.dp).padding(16.dp))
        } else if (controls) {
            Header(s, onBack, Modifier.align(Alignment.TopStart).fillMaxWidth().background(Scrim).padding(horizontal = 24.dp))
            Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Scrim).padding(horizontal = 24.dp, vertical = 4.dp)) {
                SeekBar(s.positionS, s.bufferedS, s.durationS, vm::seekTo)
                TimesRow(s)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TransportRow(s, vm, Modifier.weight(1f).padding(end = 24.dp))
                    FullscreenButton(exit = true, onExit)
                }
            }
        }
    }
}

@Composable
private fun Header(s: PlayerState, onBack: () -> Unit, modifier: Modifier = Modifier) {
    Row(modifier, horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Row(
            Modifier.heightIn(min = 48.dp).clickable(role = Role.Button, onClick = onBack).padding(end = 8.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Canvas(Modifier.size(18.dp)) {
                val p = Path().apply { moveTo(u(15f), u(5f)); lineTo(u(8f), u(12f)); lineTo(u(15f), u(19f)) }
                drawPath(p, TextMuted, style = Stroke(u(1.8f)))
            }
            Text("episodios", color = TextMuted, fontSize = 13.sp)
        }
        // A long title is cut; the episode number never is.
        Row(Modifier.weight(1f, fill = false).padding(start = 12.dp)) {
            Text(
                s.title, color = TextSecondary, fontSize = 13.sp, fontWeight = FontWeight.Medium,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false),
            )
            Text(
                buildAnnotatedString {
                    append(" · ep ${s.episode}")
                    if (s.watched) withStyle(SpanStyle(color = Green)) { append(" ✓") }
                },
                color = TextSecondary, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 1,
            )
        }
    }
}

/**
 * The video area's taps: a single tap calls [onToggle] at once (no double-tap wait); a double tap on the
 * left or right half seeks −10/+10 s through the same path as the buttons, with a fading `+10s` on that side.
 */
@Composable
private fun TapSeekBox(
    vm: PlayerViewModel, onToggle: () -> Unit, modifier: Modifier, content: @Composable BoxScope.() -> Unit,
) {
    val taps = remember { DoubleTapSeek() }
    var shown by remember { mutableStateOf(false) }
    var last by remember { mutableStateOf<TapAction.Seek?>(null) }
    var key by remember { mutableIntStateOf(0) }
    val toggle by rememberUpdatedState(onToggle)
    LaunchedEffect(key) {
        if (key == 0) return@LaunchedEffect
        delay(650)
        shown = false
    }
    Box(
        modifier.pointerInput(Unit) {
            detectTapGestures(onTap = { o ->
                when (val a = taps.onTap(o.x, size.width.toFloat(), SystemClock.uptimeMillis())) {
                    TapAction.Toggle -> toggle()
                    is TapAction.Seek -> {
                        if (a.undoToggle) toggle()
                        vm.seekBy(a.deltaS)
                        last = a; shown = true; key++
                    }
                }
            })
        },
    ) {
        content()
        val forward = (last?.deltaS ?: 0.0) > 0
        AnimatedVisibility(
            visible = shown, enter = fadeIn(), exit = fadeOut(),
            modifier = Modifier.align(if (forward) Alignment.CenterEnd else Alignment.CenterStart).padding(horizontal = 32.dp),
        ) {
            val total = kotlin.math.abs(last?.totalS ?: 0.0).toInt()
            Text(
                buildAnnotatedString {
                    if (forward) {
                        append("+${total}s ")
                        withStyle(SpanStyle(color = Cyan)) { append("»") }
                    } else {
                        withStyle(SpanStyle(color = Cyan)) { append("«") }
                        append(" -${total}s")
                    }
                },
                color = TextPrimary, fontSize = 15.sp, fontWeight = FontWeight.Bold,
                modifier = Modifier.background(Scrim, RoundedCornerShape(6.dp)).padding(horizontal = 14.dp, vertical = 8.dp),
            )
        }
    }
}

/** `$ probando fuentes…` and the other resolve steps, over the black video area. */
@Composable
private fun LoadingLine(s: PlayerState, modifier: Modifier) {
    if (s.error != null || s.ready || s.status.isEmpty()) return
    Text("$ ${s.status}", color = TextMuted, fontSize = 12.sp, modifier = modifier.padding(16.dp))
}

@Composable
private fun FullscreenButton(exit: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Box(modifier.background(Scrim, RoundedCornerShape(6.dp))) {
        GlyphButton(if (exit) "Salir de pantalla completa" else "Pantalla completa", size = 48, onClick = onClick) { c ->
            fullscreenIcon(c, exit)
        }
    }
}

@androidx.annotation.OptIn(UnstableApi::class)
@Composable
private fun VideoSurface(exo: Player?, modifier: Modifier) {
    AndroidView(
        factory = { context ->
            PlayerView(context).apply {
                useController = false
                setShutterBackgroundColor(android.graphics.Color.BLACK)
                setKeepContentOnPlayerReset(true)
                subtitleView?.setApplyEmbeddedStyles(true)
            }
        },
        update = { it.player = exo },
        onRelease = { it.player = null },
        modifier = modifier,
    )
}

@Composable
private fun rememberInPip(activity: Activity?): Boolean {
    val component = activity as? ComponentActivity
    var inPip by remember { mutableStateOf(component?.isInPictureInPictureMode == true) }
    DisposableEffect(component) {
        val listener = Consumer<PictureInPictureModeChangedInfo> { inPip = it.isInPictureInPictureMode }
        component?.addOnPictureInPictureModeChangedListener(listener)
        onDispose { component?.removeOnPictureInPictureModeChangedListener(listener) }
    }
    return inPip
}

/**
 * The fullscreen button locks the orientation; once the phone is physically turned the same way the
 * lock is lifted (if auto-rotate is on), so turning it back leaves fullscreen as rotation does.
 */
private class OrientationLock(private val activity: Activity?) {
    private var listener: OrientationEventListener? = null

    fun landscape() = lock(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE) { it in 60..120 || it in 240..300 }

    fun portrait() = lock(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT) { it <= 20 || it >= 340 }

    private fun lock(orientation: Int, reached: (Int) -> Boolean) {
        val a = activity ?: return
        listener?.disable()
        listener = null
        val autoRotate = Settings.System.getInt(a.contentResolver, Settings.System.ACCELEROMETER_ROTATION, 0) == 1
        // Rotation locked by the user: landscape needs the lock; leaving it just hands back to the system.
        if (!autoRotate && orientation == ActivityInfo.SCREEN_ORIENTATION_PORTRAIT) {
            a.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
            return
        }
        a.requestedOrientation = orientation
        if (!autoRotate) return
        listener = object : OrientationEventListener(a) {
            override fun onOrientationChanged(degrees: Int) {
                if (degrees == ORIENTATION_UNKNOWN || !reached(degrees)) return
                a.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                disable()
            }
        }.also { it.enable() }
    }

    fun release() {
        listener?.disable()
        listener = null
        activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
    }
}
