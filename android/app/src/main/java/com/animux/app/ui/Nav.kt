package com.animux.app.ui

import android.net.Uri
import android.util.Log
import com.animux.app.AnimuxApplication
import com.animux.app.data.downloads.DownloadsRuntime
import com.animux.app.BuildConfig
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraphBuilder
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.navArgument
import com.animux.app.data.AnimuxBackend
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.animux.app.data.Mode
import com.animux.app.data.Settings
import com.animux.app.ui.episodes.EpisodesScreen
import com.animux.app.ui.episodes.EpisodesViewModel
import com.animux.app.ui.home.HomeScreen
import com.animux.app.ui.home.HomeViewModel
import com.animux.app.ui.library.LibraryScreen
import com.animux.app.ui.library.LibraryViewModel
import com.animux.app.ui.player.AnimuxPlayer
import com.animux.app.ui.player.PlayerScreen
import com.animux.app.ui.player.PlayerViewModel
import com.animux.app.ui.player.TAG as PLAYER_TAG
import com.animux.app.ui.settings.SettingsScreen
import com.animux.app.ui.settings.SettingsViewModel
import com.animux.app.ui.search.SearchScreen
import com.animux.app.ui.search.SearchViewModel
import kotlinx.coroutines.Dispatchers
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.SurfaceBar

/**
 * Builders Uri.encode each argument once; Navigation Compose decodes path and query
 * arguments once when the destination reads them. Read `arguments` as given: never decode again.
 */
object Routes {
    const val INICIO = "inicio"
    const val BUSCAR = "buscar"
    const val BIBLIOTECA = "biblioteca"
    const val AJUSTES = "ajustes"
    const val EPISODES = "episodes/{id}?title={title}&mode={mode}"
    const val PLAYER = "player/{id}/{episode}?title={title}&mode={mode}&source={source}&server={server}"

    fun episodes(id: String, title: String, mode: Mode) =
        "episodes/${Uri.encode(id)}?title=${Uri.encode(title)}&mode=${Uri.encode(mode.name)}"

    fun player(
        id: String, episode: String, title: String, mode: Mode,
        source: String = "auto", server: String = "auto",
    ) = "player/${Uri.encode(id)}/${Uri.encode(episode)}?title=${Uri.encode(title)}" +
        "&mode=${Uri.encode(mode.name)}&source=${Uri.encode(source)}&server=${Uri.encode(server)}"
}

private class Tab(val route: String, val label: String, val icon: DrawScope.(Color) -> Unit)

private val tabs = listOf(
    Tab(Routes.INICIO, "inicio") { c -> // house
        val p = Path().apply {
            moveTo(s(4f), s(11f)); lineTo(s(12f), s(5f)); lineTo(s(20f), s(11f))
            lineTo(s(20f), s(19f)); lineTo(s(4f), s(19f)); close()
        }
        drawPath(p, c, style = stroke())
    },
    Tab(Routes.BUSCAR, "buscar") { c -> // magnifier
        drawCircle(c, radius = s(6f), center = Offset(s(11f), s(11f)), style = stroke())
        drawLine(c, Offset(s(16f), s(16f)), Offset(s(20f), s(20f)), strokeWidth = sw(), cap = StrokeCap.Round)
    },
    Tab(Routes.BIBLIOTECA, "biblioteca") { c -> // books
        drawRect(c, Offset(s(5f), s(4f)), Size(s(4f), s(16f)), style = stroke())
        drawRect(c, Offset(s(11f), s(4f)), Size(s(4f), s(16f)), style = stroke())
        val p = Path().apply {
            moveTo(s(17f), s(5f)); lineTo(s(20f), s(6f)); lineTo(s(17f), s(20f)); lineTo(s(14f), s(19f)); close()
        }
        drawPath(p, c, style = stroke())
    },
    Tab(Routes.AJUSTES, "ajustes") { c -> // sun-like gear
        drawCircle(c, radius = s(3f), center = Offset(s(12f), s(12f)), style = stroke())
        for ((x1, y1, x2, y2) in listOf(
            listOf(12f, 3f, 12f, 6f), listOf(12f, 18f, 12f, 21f),
            listOf(3f, 12f, 6f, 12f), listOf(18f, 12f, 21f, 12f),
        )) drawLine(c, Offset(s(x1), s(y1)), Offset(s(x2), s(y2)), strokeWidth = sw(), cap = StrokeCap.Round)
    },
)

// Icons are authored on a 24-unit grid (as in the mockup) and scaled to the canvas.
private fun DrawScope.s(v: Float) = v * size.width / 24f
private fun DrawScope.sw() = s(1.8f)
private fun DrawScope.stroke() = Stroke(width = sw())

@Composable
fun BottomBar(nav: NavHostController) {
    val backStack by nav.currentBackStackEntryAsState()
    val current = backStack?.destination?.route
    val selected = tabs.firstOrNull { it.route == current }?.route
    // Hide on sub-screens (episodes, player): they are reached from a tab.
    if (selected == null) return
    Column(Modifier.background(SurfaceBar)) {
        androidx.compose.material3.HorizontalDivider(color = Lines)
        Row(Modifier.navigationBarsPadding().height(72.dp).fillMaxWidth()) {
            tabs.forEach { tab ->
                val color = if (tab.route == selected) MaterialTheme.colorScheme.primary
                else MaterialTheme.colorScheme.onSurfaceVariant
                Column(
                    Modifier.weight(1f).fillMaxSize().clickable { nav.navigateTab(tab.route) },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically),
                ) {
                    Canvas(Modifier.size(22.dp)) {
                        tab.icon(this, color)
                    }
                    Text(tab.label, color = color, style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
}

fun NavHostController.navigateTab(route: String) {
    navigate(route) {
        popUpTo(graph.findStartDestination().id) { saveState = true }
        launchSingleTop = true
        restoreState = true
    }
}

@Composable
fun AnimuxNavHost(
    nav: NavHostController,
    backend: AnimuxBackend,
    settings: Settings,
    modifier: Modifier = Modifier,
    onHomeReady: () -> Unit = {},
) {
    // A title Inicio asked Buscar to search; Buscar takes it once. Not a route argument: tabs restore
    // their saved state, which could bring back an older query instead.
    var pendingSearch by rememberSaveable { mutableStateOf<String?>(null) }
    NavHost(nav, startDestination = Routes.INICIO, modifier = modifier) {
        composable(Routes.INICIO) {
            val vm: HomeViewModel = viewModel(factory = viewModelFactory {
                initializer { HomeViewModel(backend, settings, Dispatchers.Main.immediate) }
            })
            val homeReady = vm.state.collectAsState().value.ready
            LaunchedEffect(homeReady) { if (homeReady) onHomeReady() }
            HomeScreen(
                vm,
                onSearch = { nav.navigateTab(Routes.BUSCAR) },
                onOpen = { id, title, mode -> nav.navigate(Routes.episodes(id, title, mode)) },
                onPlay = { id, episode, title, mode -> nav.navigate(Routes.player(id, episode, title, mode)) },
                onSearchTitle = { title -> pendingSearch = title; nav.navigateTab(Routes.BUSCAR) },
                onLibrary = { nav.navigateTab(Routes.BIBLIOTECA) },
            )
        }
        composable(Routes.BUSCAR) {
            val vm: SearchViewModel = viewModel(factory = viewModelFactory {
                initializer { SearchViewModel(backend, settings, Dispatchers.Main.immediate) }
            })
            LaunchedEffect(pendingSearch) {
                pendingSearch?.let { vm.presearch(it); pendingSearch = null }
            }
            SearchScreen(
                vm, onOpen = { id, title, mode -> nav.navigate(Routes.episodes(id, title, mode)) },
                autoFocus = pendingSearch == null,
            )
        }
        composable(Routes.BIBLIOTECA) {
            val downloads = downloads()
            val vm: LibraryViewModel = viewModel(factory = viewModelFactory {
                initializer { LibraryViewModel(backend, Dispatchers.Main.immediate, downloads) }
            })
            LibraryScreen(
                vm,
                onOpen = { id, title, mode -> nav.navigate(Routes.episodes(id, title, mode)) },
                onPlay = { id, title, mode, episode -> nav.navigate(Routes.player(id, episode, title, mode, "auto", "auto")) },
            )
        }
        composable(Routes.AJUSTES) {
            val downloads = downloads()
            val vm: SettingsViewModel = viewModel(factory = viewModelFactory {
                initializer { SettingsViewModel(backend, Dispatchers.Main.immediate, downloads, settings) }
            })
            SettingsScreen(settings, vm)
        }
        detailDestinations(
            episodes = { entry ->
                // Navigation already decoded these once: use as given.
                val args = entry.arguments
                val id = args?.getString("id").orEmpty()
                val title = args?.getString("title").orEmpty()
                val mode = Mode.fromName(args?.getString("mode"))
                val downloads = downloads()
                val vm: EpisodesViewModel = viewModel(factory = viewModelFactory {
                    initializer { EpisodesViewModel(backend, id, title, mode, Dispatchers.Main.immediate, downloads) }
                })
                EpisodesScreen(
                    vm,
                    onBack = { nav.popBackStack() },
                    onPlay = { episode, source, server -> nav.navigate(Routes.player(id, episode, title, mode, source, server)) },
                )
            },
            player = { entry ->
                val args = entry.arguments
                val id = args?.getString("id").orEmpty()
                val episode = args?.getString("episode").orEmpty()
                val title = args?.getString("title").orEmpty()
                val mode = Mode.fromName(args?.getString("mode"))
                val source = args?.getString("source") ?: "auto"
                val server = args?.getString("server") ?: "auto"
                val context = LocalContext.current.applicationContext
                val vm: PlayerViewModel = viewModel(factory = viewModelFactory {
                    initializer {
                        val downloads = (context as AnimuxApplication).downloads
                        PlayerViewModel(
                            backend, AnimuxPlayer(context, downloads), Dispatchers.Main.immediate,
                            log = { if (BuildConfig.DEBUG) Log.i(PLAYER_TAG, it) },
                            offline = downloads,
                            online = { isOnline(context) },
                        ).also { it.open(id, title, episode, mode, source, server) }
                    }
                })
                PlayerScreen(
                    vm, (vm.engine as AnimuxPlayer).player,
                    onBack = { nav.popBackStack() },
                    // Episodios has the fuente/calidad menus.
                    onChangeSource = { nav.popBackStack() },
                )
            },
        )
    }
}

/** Episodes and player destinations with their real argument definitions; also used by the instrumented route test. */
fun NavGraphBuilder.detailDestinations(
    episodes: @Composable (NavBackStackEntry) -> Unit,
    player: @Composable (NavBackStackEntry) -> Unit,
) {
    composable(
        Routes.EPISODES,
        arguments = listOf(
            navArgument("id") { type = NavType.StringType },
            navArgument("title") { type = NavType.StringType; defaultValue = "" },
            navArgument("mode") { type = NavType.StringType; defaultValue = Mode.SUB_ES.name },
        ),
    ) { episodes(it) }
    composable(
        Routes.PLAYER,
        arguments = listOf(
            navArgument("id") { type = NavType.StringType },
            navArgument("episode") { type = NavType.StringType },
            navArgument("title") { type = NavType.StringType; defaultValue = "" },
            navArgument("mode") { type = NavType.StringType; defaultValue = Mode.SUB_ES.name },
            navArgument("source") { type = NavType.StringType; defaultValue = "auto" },
            navArgument("server") { type = NavType.StringType; defaultValue = "auto" },
        ),
    ) { player(it) }
}

/** Any network with internet; only words the "sin conexión" error, never gates a request. */
private fun isOnline(context: android.content.Context): Boolean {
    val cm = context.getSystemService(android.net.ConnectivityManager::class.java) ?: return true
    val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false
    return caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)
}

/** The process-wide downloads runtime (created on the main thread, on first use). */
@Composable
private fun downloads(): DownloadsRuntime = (LocalContext.current.applicationContext as AnimuxApplication).downloads
