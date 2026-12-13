# Animux Android v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Phase 0 spike into the v1 Animux app for the Nothing Phone 3. It searches and plays in the four modes (sub es, sub en, dub es, dub en), resumes where you left off, keeps history and the five library lists, and lets you change source, quality and server. It plays smoothly through the HLS proxy, with the approved terminal-style UI.

**Architecture:** One Android app module (`android/app`) in Kotlin + Jetpack Compose. A Kotlin `PythonBridge` runs every Python call on a single background thread and decodes the JSON replies of `mobile_api.py`. `mobile_api.py` is the only Python entry point:
- extractors: search, episodes, episode, sources, servers;
- the HLS proxy and subtitles;
- AniList details;
- library and history, by reusing the desktop `animux-library` module.

Media3 ExoPlayer plays HLS through the local proxy and direct files as they are.

**Tech Stack:** As in Phase 0 (AGP 9.5.3, Gradle 9.6.0, Kotlin Compose plugin 2.5.0, Chaquopy 17.2.0 with Python 3.13 and `yt-dlp==2026.12.12`, Compose BOM 2026.12.00, activity-compose 1.13.0, Media3 1.11.1), plus:
- Navigation Compose;
- lifecycle-viewmodel-compose;
- Coil 3 (`coil-compose`, `coil-network-okhttp`);
- kotlinx-coroutines;
- JUnit 4 for JVM tests.

Take the latest stable version of each new library from Google Maven or Maven Central at execution time and record it in the ledger.

**Spec:** `docs/superpowers/specs/2026-12-12-animux-android-design.md`. **Phase 0 results:** `docs/superpowers/specs/2026-12-12-android-phase0-results.md`. **Mockup:** the five artboards at <https://claude.ai/artifact/FjjRkxSLRVJXcPimEZ1YgJ> (Main, Search, Episodes, Player, Library, 412×915 dp).

## Global Constraints

- **Package and build:** package and applicationId `com.animux.app`; app label `animux`; `minSdk 26`, `targetSdk 35`, `compileSdk` 37.1; `arm64-v8a` only.
- **Theme:** dark, fixed, no dynamic color.
  - Colors: background `#131118`, surface `#1b1822`, lines `#3a3446`, text `#ece8f2`, secondary `#9a93a8`, accent `#ff87ff`, cyan `#5fd7ff` for `$ comando` headers, green `#87ffaf` for OK states.
  - Single font: JetBrains Mono (TTF bundled in `res/font`, OFL license file added to `android/app/src/main/assets/licenses/`).
- **Accessibility:** touch targets ≥ 48 dp; `contentDescription` on every icon-only control; AA contrast (the palette above already meets it on `#131118`).
- **Navigation:** bottom bar with 4 destinations: inicio, buscar, biblioteca, ajustes. Episodios and Reproductor are pushed screens.
- **Python threads:** every Python call goes through `PythonBridge` on one dedicated single-thread dispatcher, never on the main thread. *Builder's call:* one lane, because `AnimeExtractor` keeps per-session state that is not proven thread-safe.
- **One copy of shared logic:**
  - Library and history logic lives in Python. Gradle syncs the repo's `animux-library` script into the generated Python dir as `animux_library.py`, next to `extractors/`, and `mobile_api` imports it.
  - *Builder's call*, deviating from the spec's "Repositorios Kotlin" box: the desktop already has this logic with atomic writes, so a Kotlin copy would fork it, which is an anti-goal. Kotlin repositories stay thin wrappers over the bridge.
- **Data files:** `library.json` (desktop schema, plus optional `resume` and `progress` per entry) and `history.json`, both in `Context.filesDir`. Python receives the paths from `mobile_api.configure(files_dir, cache_dir)`.
- **Player:**
  - `DefaultLoadControl` min 50 s, max 300 s, target 256 MB.
  - Subtitles go through `mobile_api.subtitle` (content-typed) and load with `DefaultDataSource`.
  - Log `onLoadError` under tag `Animux`.
- **Copy voice:** Spanish, terminal style. Status lines name what is happening, for example `probando miruro…`. Errors say what failed and what to do, for example `jkanime no respondió · cambia de fuente o reintenta`.
- **Desktop suite:** stays as today. All tests pass except the pre-existing `test_anidb_uses_japanese_audio_for_sub_and_english_for_dub`.
- **Device:** the user approved installing on their phone in this project. Uninstalling the spike (`com.animux.spike`) needs a fresh yes.

## Review Focus

- **App goes to the background or the episode changes while a resolve or proxy start is in flight:** the stale result must not start playback. Use a generation counter in `PlayerViewModel` and drop results whose generation is old. Task 6 has a JVM test.
- **Library written by the desktop helper with unknown or missing fields** (no `progress`, extra keys): the app must read it and keep the unknown keys when writing. Task 1 has a test.
- **Episode numbers like `12.5`, or a show with 0 episodes:** the grid, the "next episode" logic and progress must not crash or skip. Task 1 and Task 4 have tests.
- **No network or every source fails:** every screen shows a terminal-style error line with a retry action, never a blank screen or a spinner forever. Each ViewModel test covers its error state.
- **Watched threshold:** reaching 90 % of the duration marks the episode watched exactly once and clears its partial progress. Task 1 has a test.

---

### Task 1: Python facade v1 (library, history, progress, details, sources, servers, hardening)

**Files:**
- Modify: `android/app/src/main/python/mobile_api.py`
- Modify: `android/app/build.gradle.kts` (Sync also copies `../animux-library`, renamed to `animux_library.py`)
- Modify: `extractors/__init__.py` (`_SpeedSelection.accept` records `cdn_bytes_per_second` and `cdn_ratio` on the result it measured)
- Test: `tests/test_mobile_api.py`, `tests/test_stream_speed_selection.py`

**Interfaces.** Produces the following. Every function returns JSON `{"ok": true, ...}` or `{"ok": false, "error": str}` and never raises. `None` arguments are treated as `""`.

| Function | Returns |
|---|---|
| `configure(files_dir, cache_dir)` | `{}`; stores the paths |
| `search(query, lang, dub)` | as in Phase 0, plus each item gets `"episodes"` when known |
| `episodes(item_id, lang, dub, title)` | as in Phase 0 |
| `episode(item_id, number, lang, dub, title, source="auto", server="auto")` | `result` adds `cdn_bytes_per_second`, `cdn_ratio` (floats; `0` when not measured), `source`, `server_label` |
| `sources(item_id, number, lang, dub, title)` | `{"sources": [{"source_id", "label", "status", "detail"}]}` from `AnimeExtractor.list_episode_sources` |
| `servers(item_id, number, lang, dub, title, source)` | `{"servers": [{"candidate_id", "label", "quality", "status"}]}` |
| `details(title)` | `{"cover_url", "synopsis", "total_episodes"}`, from the AniList GraphQL search by title over `urllib`; HTML tags are stripped from the synopsis and it is cut to 600 chars |
| `subtitle(url, referer, origin)` | as in Phase 0, but the file goes in `cache_dir` as `sub-<sha1(url)[:12]><ext>`, written to a temp file and `os.replace`d, and reads are capped at 5 MB |
| `proxy_start(url, referer, origin)`, `proxy_stop()` | as in Phase 0 |
| `library(view)` | `view` ∈ `watching`, `watch_later`, `completed`, `dropped`, `favorites`, `all`; `{"entries": [entry…]}` sorted like the desktop `sorted_entries` |
| `library_upsert(item_id, title, lang, mode, total)` | `{"entry"}` |
| `library_status(item_id, status)` | `{"entry"}` |
| `library_favorite(item_id, favorite)` | `{"entry"}` |
| `library_remove(item_id)` | `{}` |
| `progress(item_id, title, lang, mode, episode, position_s, duration_s, total)` | `{"entry", "watched": bool}`; details below |
| `history(limit)` | `{"items": [{"id", "title", "episode", "mode", "language", "updated_at"}]}`, newest first |

`progress(...)` writes:
- the entry's `resume = {episode, position_s, duration_s, updated_at}` and `progress[episode] = position_s`;
- an upsert into `history.json` keyed by `id`.

When `position_s >= 0.9 * duration_s`, it applies the desktop watch logic: `watched_episodes`, `last_episode`, status changes and `completed` on the last episode. It then removes `progress[episode]` and returns `watched: true`.

Library writes use `animux_library.load_library` and `atomic_write`, and keep unknown keys.

The `AnimeExtractor` instance is created lazily inside the `try`.

- [ ] **Step 1: Write failing tests** (in `tests/test_mobile_api.py`, add `android/app/src/main/python` and the repo root to `sys.path`; tests import `animux-library` with `importlib.machinery.SourceFileLoader` under the name `animux_library`).
  - `test_none_arguments_are_empty_strings`: `episode(None, "1", "en", False, None)` reaches the fake as `title_or_id == ""`.
  - `test_lazy_extractor_failure_is_json`: patch the factory to raise; `search` returns `ok: false`.
  - `test_progress_creates_entry_resume_and_history`.
  - `test_progress_90_percent_marks_watched_once_and_clears_partial`: call it twice at 95 %; `watched_episodes == ["3"]` and `"3" not in progress`.
  - `test_progress_last_episode_completes_show`: `total=12`, `episode="12"` gives status `completed`.
  - `test_decimal_episode_progress`: `"12.5"` is kept as the key and sorted after `"12"`.
  - `test_unknown_keys_survive_writes`: seed `library.json` with `"custom": 1`; after `library_status` it is still there.
  - `test_library_views_and_favorites`.
  - `test_history_newest_first_and_limit`.
  - `test_subtitle_hashed_name_atomic_and_capped`: the body is 6 MB, so the reply is `ok: false`.
  - `test_details_parses_anilist` (patch `_post_json`).
  - `test_sources_and_servers_shape` (fake extractor).
  - `test_episode_includes_cdn_fields`.
  - In `tests/test_stream_speed_selection.py`: `test_measured_result_carries_cdn_fields`, with a probe ratio of 3.0 and bytes/s of 900 000 on the result.
- [ ] **Step 2: Run them and confirm they fail.** Run `python3 -m unittest tests.test_mobile_api tests.test_stream_speed_selection`. Expected: the new tests fail with `AttributeError` or assertion errors.
- [ ] **Step 3: Implement it.** Use `animux_library.new_entry` through a small `argparse.Namespace` to build entries, so field defaults match the desktop. Add a `Sync` `from(rootProject.file("../animux-library")) { rename { "animux_library.py" } }`.
- [ ] **Step 4: Run the new tests, then the full suite.** Expected: the new tests pass, and the only failure is the pre-existing one.
- [ ] **Step 5: Commit** with the message `feat(android): v1 Python facade with library, history and progress`.

---

### Task 2: App shell: package, theme, font, navigation, PythonBridge

**Files:**
- Modify: `android/app/build.gradle.kts` (namespace and applicationId `com.animux.app`, label, new dependencies, `testImplementation("junit:junit:4.13.2")`)
- Delete: `android/app/src/main/java/com/animux/spike/*`
- Create:
  - `android/app/src/main/java/com/animux/app/{MainActivity.kt, AnimuxApp.kt}`
  - `ui/theme/{Color.kt, Type.kt, Theme.kt}`
  - `ui/Nav.kt`
  - `data/{PythonBridge.kt, Json.kt, Models.kt}`
  - `res/font/jetbrains_mono_{regular,bold}.ttf`
  - `assets/licenses/JetBrainsMono-OFL.txt`
- Test: `android/app/src/test/java/com/animux/app/data/JsonTest.kt`

**Interfaces:**
- `data class SearchItem(id, title, totalEpisodes: Int, extractor)`
- `data class Stream(url, referer, origin, extractor, audioLang, subtitleUrl, ext, cdnBytesPerSecond: Double, cdnRatio: Double, source, serverLabel)`
- `data class LibraryEntry(id, title, status, language, mode, watchedEpisodes: List<String>, lastEpisode: String?, totalEpisodes: Int?, favorite: Boolean, resume: Resume?, progress: Map<String, Double>)`
- `data class Resume(episode, positionS: Double, durationS: Double)`
- `data class HistoryItem(id, title, episode, mode, language)`
- `sealed interface Reply<out T> { Ok(value: T); Err(message: String) }`
- `object Json` with one pure decoder per facade reply: `search(String): Reply<List<SearchItem>>` and the others the same way.
- `class PythonBridge(context)`, where each facade function is a `suspend fun` returning `Reply<…>` and running on `Dispatchers.IO.limitedParallelism(1)`. It calls `configure(filesDir, cacheDir)` once on first use.
- `enum class Mode(lang, dub, label)` with `SUB_ES("es", false, "sub es")`, `SUB_EN`, `DUB_ES`, `DUB_EN`.

Steps:

- [ ] **Step 1: Write failing JVM tests** in `JsonTest`:
  - `decodesSearchReply`;
  - `decodesErrorReply`;
  - `streamMissingCdnFieldsDefaultToZero`;
  - `libraryEntryWithoutProgressOrResume`;
  - `decimalEpisodeKeysKept`.
- [ ] **Step 2: Watch them fail.** Run `./gradlew :app:testDebugUnitTest`; expect compilation failures.
- [ ] **Step 3: Implement the shell.**
  - Fetch the font TTFs from the official JetBrains Mono GitHub release and verify the archive's published SHA-256.
  - The Theme maps the palette onto a Material 3 `darkColorScheme` (`primary = accent`, `background`, `surface`, `onSurface = text`, `outline = lines`) and the typography is all JetBrains Mono.
  - `Nav` holds the bottom bar with 4 destinations plus the `episodes/{id}?title=&mode=` and `player/{id}/{episode}?title=&mode=&source=&server=` routes.
- [ ] **Step 4: Check it.**
  - `./gradlew :app:testDebugUnitTest :app:assembleDebug` succeeds.
  - Install the app, start it and take a screenshot: an empty Inicio with the bottom bar in the mockup colors.
- [ ] **Step 5: Commit** with the message `feat(android): app shell with theme, navigation and Python bridge`.

---

### Task 3: Inicio and Buscar

**Files:**
- Create: `ui/home/{HomeScreen.kt, HomeViewModel.kt}`, `ui/search/{SearchScreen.kt, SearchViewModel.kt}`, `data/Settings.kt` (DataStore or SharedPreferences: default `Mode`, recent searches with a maximum of 8)
- Test: `android/app/src/test/.../HomeViewModelTest.kt`, `SearchViewModelTest.kt`, `ui/search/MatchHighlightTest.kt`

**Interfaces:**
- `fun highlight(query: String, title: String): List<IntRange>`: fzf-style highlighting. Each query character is matched in order, case-insensitively and accent-insensitively.
- `SearchViewModel` state `{query, mode, results, selected, details, status, error}`. Input is debounced by 350 ms. A `status` line reads like `$ buscar · sub es · probando…`.
- `HomeViewModel` state `{mode, continueEntry: LibraryEntry?, history}`. `continueEntry` is the entry with the newest `resume`.

**What each screen shows** (from the mockup):
- **Inicio:**
  - the real ASCII logo and the `night signal · anime en tu bolsillo` line;
  - a search field that opens Buscar;
  - mode chips `sub es · sub en · dub es · dub en`;
  - a `$ continuar` card with title, `ep N / total`, a block progress bar, `mm:ss de mm:ss` and `mode · source`, plus a `seguir viendo` action;
  - `$ historial` rows, with `✓` when complete.
- **Buscar:**
  - the `❯` prompt with a counter `n/m`;
  - result rows with a `▌` selection bar, the highlighted title and `N eps · source`;
  - a preview with cover (Coil), native title, synopsis and `visto hasta el ep N` when the show is in the library;
  - `$ recientes` chips.

Steps:

- [ ] **Step 1: Write failing tests.**
  - `highlight("frrn","Sousou no Frieren")` gives the ranges of F, r, r, n in order, and `highlight("xyz","abc")` is empty.
  - Search VM: the debounce issues one bridge call for typing `f-r-i` within 350 ms; an error reply sets `error` with a retry; a mode change re-runs the query.
  - Home VM: it picks the newest resume, and an empty library shows no continue card.
  - Use a fake bridge interface, `AnimuxBackend`, which `PythonBridge` implements.
- [ ] **Step 2: Watch them fail.**
- [ ] **Step 3: Implement both screens.**
- [ ] **Step 4: Run the tests, then check on the device.**
  - Unit tests pass.
  - On the device:
    - type "frieren" in Buscar and see results with highlighted letters and a cover preview;
    - switch to `dub es` and the results change.
  - Take screenshots and compare them with the Main and Search artboards: layout, colors and font.
- [ ] **Step 5: Commit** with the message `feat(android): home and fzf-style search`.

---

### Task 4: Episodios

**Files:**
- Create: `ui/episodes/{EpisodesScreen.kt, EpisodesViewModel.kt}`
- Test: `EpisodesViewModelTest.kt`

**Interfaces:**
- State `{title, mode, episodes: List<EpisodeCell(number, state: WATCHED|PARTIAL|NEW)>, entry, sources, selectedSource, servers, selectedServer, cdnLine, status, error}`.
- `fun cells(numbers, entry): List<EpisodeCell>`:
  - a number is `WATCHED` when it is in `watchedEpisodes`;
  - it is `PARTIAL` when it is in `progress`;
  - otherwise it is `NEW`;
  - order follows the facade's numeric order.
- `fun cdnLine(bytesPerSecond, ratio)` returns something like `● cdn 1.4 MB/s · 5× más rápido que el video`, or `● cdn sin medir` when the ratio is 0.

The screen follows the mockup:
- a grid of episode buttons in three states, with legend `■ visto ■ a medias ■ sin ver`;
- source and quality dropdowns: sources come from `sources()` and servers from `servers()`, and both load lazily when opened;
- a `seguir ep N · mm:ss` button;
- `+ ver después` (`library_status watch_later`) and `♥ favorito` (`library_favorite`).

Tapping a cell opens the Player with the chosen source and server (`auto` by default).

- [ ] **Step 1: Write failing tests** for:
  - cells with `12.5` and an empty list;
  - `cdnLine` formatting;
  - the "seguir" target, which is the resume episode or else the first `NEW` cell;
  - favorite and watch-later calling the bridge and updating state;
  - the error state when `episodes()` fails.
- [ ] **Step 2: Watch them fail.**
- [ ] **Step 3: Implement the screen.**
- [ ] **Step 4: Run the tests, then check on the device.** Use Frieren in `sub es`: the grid shows 28 cells, and after Task 6 the watched and partial cells reflect real progress. Take a screenshot and compare it with the Episodes artboard.
- [ ] **Step 5: Commit** with the message `feat(android): episodes grid with source, quality and library actions`.

---

### Task 5: Biblioteca and Ajustes

**Files:**
- Create: `ui/library/{LibraryScreen.kt, LibraryViewModel.kt}`, `ui/settings/SettingsScreen.kt`
- Test: `LibraryViewModelTest.kt`

**Interfaces:**
- Five tabs with counts: viendo, ver después, completado, favoritos, abandonado.
- Rows show the title, `seen/total`, a 20-block bar (`█`/`░`) and the mode.
- Swiping a row left opens a "mover a…" sheet that calls `library_status`, or removes the row.
- The footer reads `Tu biblioteca se guarda en el teléfono.` and `Desliza una fila a la izquierda para moverla a otra lista.`
- `fun blocks(seen: Int, total: Int?, width = 20): String`. When the total is unknown or 0, it shows `seen` episodes with no bar.
- Ajustes shows the default mode only (spec: no full settings in v1), plus the app version and the licenses (JetBrains Mono OFL, GPL-3 for animux).

- [ ] **Step 1: Write failing tests:**
  - `blocks(13,28)` has 9 filled blocks;
  - `blocks(1,null)` falls back correctly;
  - moving an entry changes the counts;
  - the remove action works;
  - an empty list shows the right empty state for each list.
- [ ] **Step 2: Watch them fail.**
- [ ] **Step 3: Implement both screens.**
- [ ] **Step 4: Run the tests, then check on the device.** Take a screenshot and compare it with the Library artboard.
- [ ] **Step 5: Commit** with the message `feat(android): library lists and minimal settings`.

---

### Task 6: Reproductor

**Files:**
- Create: `ui/player/{PlayerScreen.kt, PlayerViewModel.kt, AnimuxPlayer.kt}`, which replaces the spike's `SpikePlayer`
- Modify: `AndroidManifest.xml`. The player activity or route gets `supportsPictureInPicture`. The app needs no new permissions beyond `INTERNET`.
- Test: `PlayerViewModelTest.kt`

**Interfaces:**
- `PlayerViewModel.open(id, title, episode, mode, source, server)` works in this order:
  1. It bumps `generation`.
  2. It sets `status = "probando <source|fuentes>…"`.
  3. It calls `episode()`.
  4. It calls `subtitle()` when there is one.
  5. It calls `proxy_start()` for HLS, or plays the URL directly otherwise.
  6. It emits `PlaybackRequest(url, hls, subtitlePath, subtitleMime, audioLang, startS)`, where `startS` comes from `progress[episode]` or `resume`.

  Results whose generation is older than the current one are dropped.
- `onPosition(positionS, durationS)` is called every 10 s, on pause and on stop, and calls `progress()`. When the reply has `watched: true`, the UI marks the episode as watched.
- `next()`: the next episode in the numeric list. It resolves in the background once the current episode is `READY`, so it shows as `siguiente · ep 14 ya cargando`, and it plays at the end of playback or on tap.
- The `$ animux status` panel shows:
  - `fuente <source> · <quality>`;
  - `cdn <MB/s> · <ratio>× el video`;
  - `proxy 6 descargas a la vez`;
  - `buffer <m:ss> por delante`, from `bufferedPosition - position`.
- Controls:
  - a progress bar showing what is already loaded (`cargado hasta mm:ss`) and the current position;
  - −10 s and +10 s;
  - menus for subtitles on/off, audio track (from `currentTracks`) and server, which opens the `servers()` list and reopens the episode with the server chosen;
  - fullscreen landscape on rotate or tap;
  - PiP when the user leaves the app during playback;
  - keep the screen on while playing;
  - `proxy_stop()` and release in `onStop` when not in PiP, and before every `open`.

Steps:

- [ ] **Step 1: Write failing tests** (fake backend and fake clock):
  - `staleResolveIsDropped`: open ep 1, then open ep 2 before ep 1's reply arrives; only ep 2 is emitted.
  - `resumeStartsAtSavedPosition`.
  - `ninetyPercentMarksWatchedOnce`.
  - `nextEpisodeAfterDecimal`: the list `[12, 12.5, 13]` goes from 12.5 to 13.
  - `lastEpisodeHasNoNext`.
  - `directMp4SkipsProxy`.
  - `errorShowsRetryAndChangeSource`.
- [ ] **Step 2: Watch them fail.**
- [ ] **Step 3: Implement the player.**
- [ ] **Step 4: Run the tests, then check on the device with each mode.**
  - **Frieren ep 1 in each mode** (logcat tag `Animux` gives the CHECK-like lines):
    - en sub: video, English subtitles and Japanese audio;
    - en dub: English audio;
    - es sub: JKAnime;
    - es dub: AnimeAV1 MP4.
  - **Resume:** stop at about 3 min, reopen, and it starts there.
  - **Next episode:** seek to the end and ep 2 starts.
  - **Lifecycle:** rotate to fullscreen; Home during playback gives PiP.
  - **Health:** no ANR in logcat (`Input dispatching timed out` count 0).
  - **Evidence:** take screenshots in portrait and landscape and compare them with the Player artboard.
- [ ] **Step 5: Commit** with the message `feat(android): player with resume, next episode, server switch and PiP`.

---

### Task 7: End-to-end pass on the phone and spike removal

**Files:**
- Modify: `docs/superpowers/specs/2026-12-12-android-phase0-results.md`, adding a `## v1 en el teléfono` section.
- Modify: `README.md`, adding a short "Android" section on how to build with `cd android && ./gradlew :app:assembleDebug` and install with `adb install -r`.

Steps:

- [ ] **Step 1: Do the manual walk on the device**, which is the spec's in-device test:
  - go through the five screens;
  - play one episode per mode;
  - add a show to each library list;
  - check that `history.json` and `library.json` exist in the app's files. Use `adb shell run-as com.animux.app cat files/library.json` and check that its keys match the desktop schema.

  Record the timings (cold start to the first screen, search, and resolve per mode) in the results doc.
- [ ] **Step 2: Remove the spike.** **Ask the user**, then run `adb uninstall com.animux.spike`.
- [ ] **Step 3: Run the desktop suite** and expect only the pre-existing failure. Then commit with the message `docs(android): v1 device results and build instructions`.
