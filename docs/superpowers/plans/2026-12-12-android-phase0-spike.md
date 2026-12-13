# Android Phase 0 Spike Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove on the Nothing Phone 3 that the shared Python extractors run in-process (Chaquopy) and that an episode plays smoothly in ExoPlayer through the local HLS proxy, before any real UI is built.

**Architecture:** A minimal Android app in `android/` with one Compose screen. A Python facade `mobile_api.py` wraps `AnimeExtractor` and `HlsPrefetchProxy` and returns JSON strings. A Gradle `Sync` task copies `extractors/` and `extractor.py` into a generated, git-ignored Python source dir at build time, so nothing is duplicated in git. The screen runs the Phase 0 checks, logs each result to logcat under tag `AnimuxSpike`, and plays the resolved stream through the proxy with ExoPlayer.

**Tech Stack:** AGP 9.5.3, Gradle wrapper (the version AGP 9.5.3 requires), Kotlin Compose compiler plugin 2.5.0, Chaquopy 17.2.0 with Python 3.13, Compose BOM 2026.12.00, activity-compose 1.13.0, Media3 1.11.1 (exoplayer, exoplayer-hls, ui). JDK: Android Studio's bundled JBR.

**Spec:** `docs/superpowers/specs/2026-12-12-animux-android-design.md` (sections "Arquitectura (A)" and "Fase 0"). Plan 2 of 3; plan 3 (the full app) is written from this spike's results.

## Global Constraints

- Device: Nothing Phone 3, model A024, Android 15 (API 35), `arm64-v8a`; connected over USB with adb authorized (serial `<serial del teléfono>`).
- Package: `com.animux.spike`; `minSdk 26`; `compileSdk`/`targetSdk 35`; Chaquopy `abiFilters("arm64-v8a")` only.
- Python sources come from the repo root via the Gradle `Sync` task into `android/app/build/generated/animux-python/`; no copy of `extractors/` is committed under `android/`.
- No `subprocess` on Android. Extractor paths that need `curl`, `yt-dlp` or `curl-cffi` are already guarded by `shutil.which` and are skipped. Verified on desktop with those binaries removed from PATH: JKAnime (es) and Miruro (en) both resolve.
- Cleartext HTTP is allowed only for `127.0.0.1` (the proxy), via `network_security_config.xml`.
- ExoPlayer buffer: `DefaultLoadControl` with min 50 s, max 300 s and target 256 MB. Prefer the `audio_lang` of the result; attach `subtitle_url` as a `text/vtt` side-loaded track when present.
- **Ask the user before the first `adb install`** on their phone. Later reinstalls of the same spike package are covered by that approval.
- The desktop suite must stay as it is today: all pass except the pre-existing `test_anidb_uses_japanese_audio_for_sub_and_english_for_dub`.
- Disk: about 11 GB free on the Mac. Before building, check `df -h ~`; stop and tell the user if under 5 GB.

## Review Focus

- **Extractor exception, empty result or proxy start failure:** the facade returns `{"ok": false, "error": "<message>"}`, never raises across the Java boundary (Task 1 test).
- **Playback moves to another episode or the app goes to the background:** the previous proxy stops (`proxy_stop` is idempotent; Task 1 test; Task 3 calls it in `onStop` and before each start).
- **A Miruro `origin` or `referer` reaches the proxy:** it is passed to `HlsPrefetchProxy` verbatim. ExoPlayer talks only to `127.0.0.1` and needs no headers (Task 1 test asserts the arguments).
- **Python work happens off the main thread:** every facade call runs on `Dispatchers.IO`; an ANR shows up in logcat as `Input dispatching timed out` (Task 3 Step 4 greps for it).
- **Gradle `Sync` would miss `extractors/` changes:** the task is wired as an input of Chaquopy's Python merge, so a rebuild picks up edits (Task 2 check: build, touch a file, rebuild, assert the generated copy changed).

---

### Task 1: Python facade `mobile_api.py`

**Files:**
- Create: `android/app/src/main/python/mobile_api.py`
- Test: `tests/test_mobile_api.py` (adds `android/app/src/main/python` to `sys.path`)

**Interfaces:**
- Produces, all returning a JSON `str`, all catching every exception into `{"ok": false, "error": str}`:
  - `search(query: str, lang: str, dub: bool) -> {"ok": true, "items": [{"id", "title", "total_episodes", "extractor"}]}`
  - `episodes(item_id: str, lang: str, dub: bool, title: str) -> {"ok": true, "episodes": [str]}`
  - `episode(item_id: str, number: str, lang: str, dub: bool, title: str) -> {"ok": true, "result": {url, referer, origin, extractor, audio_lang, subtitle_url, subtitle_lang, ext}}`. Missing keys become `""`.
  - `proxy_start(url: str, referer: str, origin: str) -> {"ok": true, "url": "http://127.0.0.1:<port>/p/0.m3u8"}`; stops any previous proxy first.
  - `proxy_stop() -> {"ok": true}`; idempotent.
- Uses `extractors.AnimeExtractor` (one module-level instance) and `extractors.hls_proxy.HlsPrefetchProxy(url, referer, origin=origin, workers=6, ahead=8, idle_timeout=900.0)`.

- [ ] **Step 1: Write failing tests**
  - `test_search_returns_items_json`: patch the module's extractor with a fake whose `search` returns `[{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro", "extra": 1}]`. Assert `json.loads(search("t","en",False)) == {"ok": True, "items": [{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro"}]}`.
  - `test_episode_fills_missing_keys`: the fake `get_episode` returns `{"url": "u", "extractor": "miruro"}`. Assert `result["origin"] == ""` and `result["subtitle_url"] == ""`.
  - `test_errors_become_ok_false`: the fake raises `RuntimeError("boom")`. Assert `{"ok": False, "error": "boom"}` for search, episodes and episode.
  - `test_proxy_start_passes_headers_and_restarts`: patch `HlsPrefetchProxy` with a recorder. Call `proxy_start("u1","r","https://o")` and then `proxy_start("u2","","")`. Assert the constructor args `("u1","r")` with `origin="https://o"`, that the first proxy's `stop` ran before the second `start`, and that the returned url is the fake's.
  - `test_proxy_stop_is_idempotent`: two calls, both `{"ok": True}`.
- [ ] **Step 2: Run and see them fail.** `python3 -m unittest tests.test_mobile_api` → ImportError for `mobile_api`.
- [ ] **Step 3: Implement** `mobile_api.py`. Use a `threading.Lock` around the proxy global. Keep it free of Android imports so it also runs on desktop.
- [ ] **Step 4: Run** `python3 -m unittest tests.test_mobile_api -v` → 5 OK. Then run the full suite → only the pre-existing failure.
- [ ] **Step 5: Commit** `feat(android): Python facade for the mobile app`.

---

### Task 2: Gradle project with Chaquopy that imports the extractors on device

**Files:**
- Create:
  - `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/gradle.properties`;
  - the Gradle wrapper (`android/gradlew`, `android/gradle/wrapper/*`);
  - `android/app/build.gradle.kts`;
  - `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/res/xml/network_security_config.xml`;
  - `android/app/src/main/java/com/animux/spike/MainActivity.kt` (placeholder text only in this task);
  - `android/.gitignore` (`build/`, `.gradle/`, `local.properties`, `app/build/`).
- Create: `android/local.properties` with `sdk.dir=/Users/<usuario>/Library/Android/sdk` (git-ignored).

**Interfaces:**
- Produces:
  - Gradle task `:app:syncAnimuxPython`: copies `../extractors/**/*.py` and `../extractor.py` into `app/build/generated/animux-python/`;
  - Chaquopy `sourceSets { getByName("main") { srcDir("src/main/python"); srcDir("build/generated/animux-python") } }`, with the merge task depending on `syncAnimuxPython`;
  - `Python.getInstance().getModule("mobile_api")` callable from Kotlin.

- [ ] **Step 1: Generate the wrapper.** With `JAVA_HOME` set to Studio's JBR, get the Gradle version that AGP 9.5.3 requires from the AGP 9.5 release notes. Generate the wrapper without installing Gradle system-wide: download that distribution zip to the scratchpad and run its `bin/gradle wrapper --gradle-version <v>` inside `android/`. Record the version in the ledger.
- [ ] **Step 2: Write the build files** with the Tech Stack versions:
  - Chaquopy: `version = "3.13"`, `pip { }` empty;
  - `defaultConfig { ndk { abiFilters += "arm64-v8a" } }`;
  - `buildFeatures { compose = true }`.

  `MainActivity` calls `mobile_api.search("frieren","es",false)` on `Dispatchers.IO` at start and logs the first 300 characters under `AnimuxSpike`.
- [ ] **Step 3: Build.** `cd android && ./gradlew :app:assembleDebug` → `BUILD SUCCESSFUL`, and `app/build/outputs/apk/debug/app-debug.apk` exists. A plugin-compatibility error is a plan defect: pick the nearest compatible versions, ledger the ruling and rebuild.
- [ ] **Step 4: Check the Sync input.** Run `touch extractors/miruro.py`, rebuild, and confirm the generated copy's mtime changed (Review Focus 5). Also run `unzip -l app-debug.apk | grep -c "\.py\|\.pyc"` and expect more than 0, or the Chaquopy asset zip to be present.
- [ ] **Step 5: Install on the phone.** **Ask the user first** (Global Constraints). Then run `adb install -r app/build/outputs/apk/debug/app-debug.apk`, `adb shell am start -n com.animux.spike/.MainActivity`, and `adb logcat -d -s AnimuxSpike python.stderr python.stdout | tail -40`.

  Expected: a line containing `"ok": true` and `jkanime:`. If Python raises at import (for example a missing stdlib module), fix it in the facade or a guarded import in the extractors, then add a desktop test for that guard first.
- [ ] **Step 6: Commit** `feat(android): Chaquopy spike app imports shared extractors`.

---

### Task 3: Phase 0 checks and ExoPlayer playback through the proxy

**Files:**
- Modify: `android/app/build.gradle.kts` (Media3 dependencies)
- Modify: `android/app/src/main/java/com/animux/spike/MainActivity.kt`
- Create: `android/app/src/main/java/com/animux/spike/SpikeChecks.kt`, `.../PlayerScreen.kt`

**Interfaces:**
- Consumes: Task 1's facade JSON.
- Produces:
  - `SpikeChecks.run(py): List<CheckResult(name, ok, millis, detail)>`, with the checks in this order:
    - `es-sub` resolves Frieren ep 1 from JKAnime: search `frieren`, `lang="es"`, take the first `jkanime:` item;
    - `en-sub` resolves Miruro ep 1: search `frieren`, `lang="en"`, take the first `miruro:` item, `dub=false`;
    - `en-dub` resolves the same with `dub=true`;
    - `anizone` calls `episode("anizone:<id from search>", "1", "en", false, "Frieren")` to report AniZone's status on Android.

    Each result is logged as `CHECK <name> ok=<bool> ms=<n> <detail>`.
  - The intent extra `autorun=true` runs the checks at launch and then plays the `en-sub` stream.
  - Log `PY ready ms=<n>`: ms from `onCreate` to the first facade reply.
  - Playback: `proxy_start(url, referer, origin)` builds an ExoPlayer `MediaItem` with the local url and `MimeTypes.APPLICATION_M3U8`. When `subtitle_url` is present, add a `SubtitleConfiguration` for it (`text/vtt`, language `en`, `SELECTION_FLAG_DEFAULT`).

    Set the `DefaultLoadControl` values from Global Constraints and `setPreferredAudioLanguage(audio_lang)`. Call `proxy_stop()` in `onStop` and before each start. Keep the screen on while playing.

    Log `PLAYER state=<READY|BUFFERING|ENDED> pos=<ms> buffered=<ms>` every 5 s, and `PLAYER error=<message>` on failure.

- [ ] **Step 1: Write the code** above. On the spike, the device run is the test (TDD exception for throwaway spike UI, per the spec's "Pruebas: En dispositivo"). Record this as a ruling.
- [ ] **Step 2: Build** with `./gradlew :app:assembleDebug` and expect `BUILD SUCCESSFUL`.
- [ ] **Step 3: Run on the phone.**
  - Reinstall and start with `adb shell am start -n com.animux.spike/.MainActivity --ez autorun true`.
  - After 90 s, run `adb logcat -d -s AnimuxSpike | grep -E "CHECK|PLAYER"`.
  - Expected:
    - `CHECK es-sub ok=true`, `CHECK en-sub ok=true` and `CHECK en-dub ok=true`;
    - `PLAYER state=READY`, with `pos` growing between lines and no `BUFFERING` after the first READY;
    - `anizone` is either result and is recorded.
- [ ] **Step 4: Check the subtitles and ANR.** Take `adb exec-out screencap -p > <scratchpad>/spike.png` while playing and look at it: video is visible and an English subtitle line is on screen once dialogue starts. Run `adb logcat -d | grep -c "Input dispatching timed out"` and expect 0.
- [ ] **Step 5: Commit** `feat(android): phase 0 checks and ExoPlayer playback through the HLS proxy`.

---

### Task 4: Phase 0 report

**Files:**
- Create: `docs/superpowers/specs/2026-12-12-android-phase0-results.md`

- [ ] **Step 1: Write the report** with:
  - each spec criterion (1–4) as met or not met, with the logged evidence (CHECK lines, the timing of each, the player state lines);
  - the screenshot path;
  - versions actually used (AGP, Gradle, Kotlin, Chaquopy, Python, Media3);
  - APK size;
  - cold-start time of the Python runtime: ms from `onCreate` to the first facade reply, logged as `PY ready ms=<n>`;
  - the AniZone outcome. `curl-cffi` has no Chaquopy wheel (index 404 on 2026-12-12), so if AniZone fails behind Cloudflare it stays desktop-only, as the spec says.
- [ ] **Step 2: Run the desktop suite once more** (only the pre-existing failure expected), then commit `docs(android): phase 0 results`.
