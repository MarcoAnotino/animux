plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.animux.spike"
    // Compose BOM 2026.12 needs to compile against 37.1; targetSdk stays 35.
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "com.animux.spike"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.0.1-spike"
        ndk { abiFilters += "arm64-v8a" }
    }

    buildFeatures { compose = true }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        // No subprocess on Android: extractors use yt-dlp as a library
        // (Spanish dub via AnimeAV1 → mp4upload needs it).
        pip { install("yt-dlp==2026.12.12") }
    }
    sourceSets {
        getByName("main") {
            srcDir("src/main/python")
            srcDir("build/generated/animux-python")
        }
    }
}

// The extractors live at the repo root and are shared with the desktop CLI.
// Copy them at build time instead of committing a duplicate under android/.
val syncAnimuxPython by tasks.registering(Sync::class) {
    from(rootProject.file("..")) {
        include("extractors/**/*.py", "extractor.py")
        exclude("**/__pycache__/**")
    }
    // The library helper has no .py extension; Python needs one to import it.
    from(rootProject.file("../animux-library")) {
        rename { "animux_library.py" }
    }
    into(layout.buildDirectory.dir("generated/animux-python"))
}

tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }
    .configureEach { dependsOn(syncAnimuxPython) }

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2026.12.00")
    implementation(composeBom)
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    val media3 = "1.11.1"
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-exoplayer-hls:$media3")
    implementation("androidx.media3:media3-ui:$media3")
}
