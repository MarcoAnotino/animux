package com.animux.app

import androidx.compose.runtime.Composable
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.animux.app.data.Mode
import com.animux.app.ui.Routes
import com.animux.app.ui.detailDestinations
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Proves what Navigation Compose really hands back for the app's own routes: args decoded exactly once. */
@RunWith(AndroidJUnit4::class)
class RouteArgsTest {
    @get:Rule
    val compose = createComposeRule()

    private val id = "jk:https://x.net/a%20b%2Fc/?q=1&r=2"
    private val title = "100% real & más #1 +x"

    private lateinit var nav: NavHostController
    private val seen = mutableMapOf<String, String?>()

    private fun host(readExtra: (androidx.navigation.NavBackStackEntry) -> Unit = {}) {
        compose.setContent {
            nav = rememberNavController()
            NavHost(nav, startDestination = Routes.INICIO) {
                composable(Routes.INICIO) { }
                detailDestinations(
                    episodes = { e ->
                        listOf("id", "title", "mode").forEach { seen[it] = e.arguments?.getString(it) }
                        readExtra(e)
                    },
                    player = { e ->
                        listOf("id", "episode", "title", "mode", "source", "server")
                            .forEach { seen[it] = e.arguments?.getString(it) }
                        readExtra(e)
                    },
                )
            }
        }
    }

    @Test
    fun episodesRouteRoundTripsPercentIds() {
        host()
        compose.runOnUiThread { nav.navigate(Routes.episodes(id, title, Mode.DUB_EN)) }
        compose.waitForIdle()
        assertEquals(id, seen["id"])
        assertEquals(title, seen["title"])
        assertEquals(Mode.DUB_EN.name, seen["mode"])
    }

    @Test
    fun playerRouteRoundTripsPercentIds() {
        host()
        compose.runOnUiThread {
            nav.navigate(Routes.player(id, "5.5", title, Mode.SUB_EN, source = "a%2Fb&c", server = "s 1"))
        }
        compose.waitForIdle()
        assertEquals(id, seen["id"])
        assertEquals("5.5", seen["episode"])
        assertEquals(title, seen["title"])
        assertEquals(Mode.SUB_EN.name, seen["mode"])
        assertEquals("a%2Fb&c", seen["source"])
        assertEquals("s 1", seen["server"])
    }
}
