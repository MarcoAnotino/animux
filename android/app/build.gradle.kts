plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.animux.app"
    // Compose BOM 2026.12 needs to compile against 37.1; targetSdk stays 35.
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "com.animux.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "0.2.0"
        manifestPlaceholders["appLabel"] = "animux"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += "arm64-v8a" }
    }

    // Release signing comes only from the environment (android/scripts/build-release.sh fills it from
    // the macOS Keychain). No env, no signing config: the preReleaseBuild check below fails the build
    // instead of producing an unsigned or debug-signed release (SEC-14).
    val releaseKeystore = providers.environmentVariable("ANIMUX_KEYSTORE").orNull
    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storePassword = providers.environmentVariable("ANIMUX_KEYSTORE_PASSWORD").orNull
                keyAlias = providers.environmentVariable("ANIMUX_KEY_ALIAS").orNull ?: "animux"
                keyPassword = providers.environmentVariable("ANIMUX_KEYSTORE_PASSWORD").orNull
            }
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = true
            isShrinkResources = true
            isDebuggable = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (releaseKeystore != null) signingConfig = signingConfigs.getByName("release")
        }
        getByName("debug") {
            // Test builds install next to the user's release app and never touch its data.
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            manifestPlaceholders["appLabel"] = "animux dev"
        }
    }

    // BuildConfig.DEBUG gates diagnostic logs out of release builds (SEC-11).
    buildFeatures {
        compose = true
        buildConfig = true
    }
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
    implementation("androidx.navigation:navigation-compose:2.10.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.11.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")
    implementation("io.coil-kt.coil3:coil-compose:3.7.0")
    implementation("io.coil-kt.coil3:coil-network-okhttp:3.7.0")

    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.navigation:navigation-testing:2.10.2")
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20260814")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.11.0")
}

// SEC-14: a release must be signed with the user's key, never unsigned or with the debug key.
tasks.matching { it.name == "preReleaseBuild" }.configureEach {
    val keystore = providers.environmentVariable("ANIMUX_KEYSTORE")
    val password = providers.environmentVariable("ANIMUX_KEYSTORE_PASSWORD")
    doFirst {
        if (!keystore.isPresent || !password.isPresent) {
            throw GradleException("release signing not configured: run android/scripts/build-release.sh")
        }
    }
}
