package com.animux.app

import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertSame
import org.junit.Test
import org.junit.runner.RunWith

/**
 * A config change the activity does not handle (dark mode, font size, locale) recreates it while
 * back-stack ViewModels survive. They and the new screens must share one Python lane and one
 * Settings, or two dispatchers call mobile_api at once and two mode flows diverge.
 */
@RunWith(AndroidJUnit4::class)
class RecreateKeepsServicesTest {
    @Test fun recreateKeepsOneBackendAndOneSettings() {
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            var backend: Any? = null
            var settings: Any? = null
            scenario.onActivity { backend = it.backend; settings = it.settings }
            scenario.recreate()
            scenario.onActivity {
                assertSame("backend after recreate", backend, it.backend)
                assertSame("settings after recreate", settings, it.settings)
            }
        }
    }
}
