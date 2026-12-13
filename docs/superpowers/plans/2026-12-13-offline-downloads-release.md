# Offline Downloads, Library Backup and Release Build Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Android app can:
- back up and restore the library;
- ship as a signed, non-debuggable release;
- download episodes or whole series and play them with no network.

**Architecture:**
- **Backup:** Python facade functions do the backup and its validation. Kotlin moves bytes through the system file picker (SAF).
- **Release:** a signing config that reads only from environment variables, filled from the macOS Keychain by a script. The debug variant gets the `.dev` id suffix so testing never touches the user's install.
- **Downloads:** Media3's `DownloadManager` (already a dependency) writes to a private `SimpleCache`. A persistent queue of our own resolves each episode right before its download, because signed URLs expire. A non-exported `dataSync` foreground service keeps the process alive while the queue has work. The player reads completed downloads through a read-only `CacheDataSource`.

**Tech Stack:** Kotlin, Jetpack Compose, Media3 1.11.1 (`exoplayer`, `exoplayer-hls`: `DownloadManager`, `DownloadHelper`, `SimpleCache`, `CacheDataSource`), Chaquopy Python 3.13, `unittest`, JUnit 4.

**Spec:** `docs/superpowers/specs/2026-12-13-offline-downloads-release-design.md`

## Global Constraints

- **Dependencies:** no new dependencies. Media3 stays at `1.11.1`; use the offline classes already in `media3-exoplayer` and `media3-exoplayer-hls`.
- **Permissions:**
  - add only `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC` and `POST_NOTIFICATIONS`;
  - no storage permission, and no `RECEIVE_BOOT_COMPLETED`.
- **Storage:**
  - downloads under `noBackupFilesDir/downloads/media` (the cache) and `noBackupFilesDir/downloads/subs`;
  - the queue in `filesDir/downloads/queue.json`;
  - every path built from hashes or ids, never from titles.
- **Download rules:**
  - download URLs must pass `isHttpsUrl` (`data/UrlPolicy.kt`): https only, and the proxy is never used for downloads;
  - limits: do not start an episode with less than `1_000_000_000` bytes free; cancel an episode above `3_000_000_000` bytes; at most `300` queue entries;
  - one Media3 download at a time (`maxParallelDownloads = 1`);
  - a failed episode gets one automatic retry with a fresh `episode()` resolve;
  - default network requirement is `Requirements.NETWORK_UNMETERED`; the setting "descargar con datos móviles" switches it to `Requirements.NETWORK`;
  - default video cap is height ≤ `720`; the setting "descargas en 1080p" raises it to `1080`; all audio and text tracks are downloaded.
- **Keys:** a download id is `"<seriesId>|<MODE_NAME>|<episode>"`, e.g. `"animeav1:https://animeav1.com/media/x|DUB_ES|12"`.
- **Service:**
  - `DownloadsService` is not exported and has `foregroundServiceType="dataSync"`;
  - its notification uses `VISIBILITY_PRIVATE` and a public version without the title.
- **Backup:**
  - format `{"format":"animux-backup","version":1,"library":{…},"history":{…}}`;
  - import is at most `5 * 1024 * 1024` bytes and replaces both files atomically (0600) only after full validation.
- **Release signing:**
  - read only from the env vars `ANIMUX_KEYSTORE`, `ANIMUX_KEYSTORE_PASSWORD` and `ANIMUX_KEY_ALIAS` (default `animux`);
  - if they are missing, `assembleRelease` fails with "release signing not configured"; never fall back to the debug key;
  - keystore at `~/.android/animux-release.jks`; the Keychain service name is `animux-release-keystore`.
- **Version:** `versionCode 2`, `versionName "0.2.0"`. Debug variant: `applicationIdSuffix ".dev"`, `versionNameSuffix "-dev"`.
- **Copy and logs:**
  - UI copy is lowercase Spanish in the existing terminal voice;
  - logs only under `BuildConfig.DEBUG`, never URLs or titles.
- **Tests:**
  - Python: `python3 -m unittest discover -s tests` (the known failure `test_anidb_uses_japanese_audio_for_sub_and_english_for_dub` is pre-existing);
  - Kotlin: `cd android && JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home" ./gradlew :app:testDebugUnitTest :app:assembleDebug`.
- **Phone rules:**
  - never run `connectedDebugAndroidTest`, because it uninstalls the app;
  - uninstalling `com.animux.app` needs the user's explicit yes at that moment.

## Review Focus

1. **The signed URL expires while an episode downloads** (HTTP 403/410 mid-way). It should get one fresh resolve and a restart, then show an error state the user can retry. It must never loop.
2. **Wi-Fi drops mid-download, then returns** while the app is open. The download pauses and resumes. There must be no duplicate entry and no second copy of the bytes.
3. **The app is killed during a download.** On the next open the queue is still there and the partial download continues. A queue entry for an already completed download is dropped, not downloaded again.
4. **The user deletes a series while one of its episodes is downloading.** That download is cancelled and all its bytes and subtitles are removed. The queue moves on to the next series.
5. **Opening an episode offline that is not downloaded**, or with no network at all, shows a clear error line ("sin conexión y sin descarga"). It must not spin forever. The next-episode button offers only downloaded episodes while offline.

---

### Task 1: Library backup export and import

**Files:**
- Modify: `android/app/src/main/python/mobile_api.py`, adding `backup_export()` and `backup_import(text)`
- Modify: `android/app/src/main/java/com/animux/app/data/PythonBridge.kt`, `data/Json.kt`
- Modify: `android/app/src/main/java/com/animux/app/ui/settings/SettingsScreen.kt`, plus a `SettingsViewModel` if the screen has none
- Test: `tests/test_mobile_api.py`; `android/app/src/test/java/com/animux/app/ui/settings/SettingsViewModelTest.kt`

**Interfaces:**
- Produces:
  - Python: `backup_export() -> json {"ok":true,"text":"<backup json>"}`, `backup_import(text: str) -> json {"ok":true,"library":<count>,"history":<count>}` or `{"ok":false,"error":…}`;
  - Kotlin: `AnimuxBackend.backupExport(): Reply<String>` and `AnimuxBackend.backupImport(text: String): Reply<BackupCounts>`, with `data class BackupCounts(val library: Int, val history: Int)`.

- [ ] **Step 1: Write the failing Python tests** in `tests/test_mobile_api.py`, in a new class `BackupTests`, using a temp `configure()` dir:
  - `test_export_contains_library_and_history`: after `library_upsert` and `progress`, the exported text parses with `format == "animux-backup"`, `version == 1`, the entry id in `library`, and the same id in `history`.
  - `test_import_round_trip_replaces_both_files`: export, `library_remove`, import, then `library("all")` has the entry again; both files are mode `0o600`.
  - `test_import_rejects_bad_input_without_touching_files`, with `subTest` over:
    - `"not json"`;
    - `{"format":"x","version":1,"library":{},"history":{}}`;
    - version `2`;
    - `"library": []`;
    - an entry that is not an object;
    - a text of `5*1024*1024 + 1` bytes.

    Each returns `ok:false`, and the bytes of `library.json` and `history.json` are unchanged.
- [ ] **Step 2: Run them.** Run `python3 -m unittest tests.test_mobile_api.BackupTests`. Expected: FAIL with `AttributeError: module 'mobile_api' has no attribute 'backup_export'`.
- [ ] **Step 3: Implement the two functions in `mobile_api.py`:**
  - hold `_library_lock`;
  - reuse `animux_library.load_library` and `atomic_write`;
  - validate every entry value with the same rule `load_library` applies (`str` key → `dict` value);
  - write `library.json` first, then `history.json`; if the second write fails, restore the first from the in-memory old copy.
- [ ] **Step 4: Run the Python tests.** Run `python3 -m unittest tests.test_mobile_api`. Expected: PASS.
- [ ] **Step 5: Write the failing Kotlin tests** in `SettingsViewModelTest`, with `FakeBackend` extended with `backupExportReply` and `backupImportReply`:
  - `exportWritesBackendTextToTheChosenDocument`: the VM's `export(writer)` calls the writer with the backend text, and the status is `"biblioteca exportada"`.
  - `importAsksForConfirmationThenReportsCounts`: `pickImport(text)` sets `pendingImport`, and nothing is called yet. `confirmImport()` calls `backupImport(text)`, and the status is `"importado: 3 series · 5 en historial"`.
  - `importErrorShowsBackendMessage`: status `"no se pudo importar: <message>"`.
  - `oversizedFileIsRefusedBeforePython`: text longer than `5*1024*1024` gives status `"archivo demasiado grande"`, and the backend is not called.
- [ ] **Step 6: Run them.** Run the Kotlin test command. Expected: compile failure, then add permissive stubs to get a behavioral RED.
- [ ] **Step 7: Implement:**
  - the bridge functions and the `Json.backupCounts` decoder;
  - the `SettingsViewModel`;
  - in `SettingsScreen`, two rows, "exportar biblioteca" and "importar biblioteca". They use `rememberLauncherForActivityResult(CreateDocument("application/json"))` with the default name `animux-biblioteca-<yyyy-MM-dd>.json`, and `OpenDocument(arrayOf("application/json","text/plain","application/octet-stream"))`;
  - reading is done through `contentResolver.openInputStream`, capped at 5 MB + 1 byte;
  - a confirmation line: "reemplazar biblioteca actual? · sí / no".
- [ ] **Step 8: Run all tests.** Run the Python and Kotlin test commands. Expected: PASS, except the known pre-existing failure.
- [ ] **Step 9: Commit:** `feat(android): export and import the library from ajustes`

### Task 2: Release build, dev variant and phone migration

**Files:**
- Modify: `android/app/build.gradle.kts`
- Create:
  - `android/app/proguard-rules.pro`;
  - `android/scripts/create-release-key.sh`;
  - `android/scripts/build-release.sh`
- Modify: `README.md` (Android section), `.gitignore` (add `*.jks`, `*.keystore`)

**Interfaces:**
- Produces:
  - `./android/scripts/build-release.sh` prints the path of a signed `app-release.apk`;
  - debug installs as `com.animux.app.dev`.

- [ ] **Step 1: Write the release config:**
  - `signingConfigs.create("release")`, reading the three env vars;
  - `buildTypes.release` with `isMinifyEnabled = true`, `isShrinkResources = true`, `proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")` and `isDebuggable = false`;
  - a `gradle.taskGraph.whenReady` check that throws `GradleException("release signing not configured: run android/scripts/build-release.sh")` when a release task runs without the env vars;
  - debug: `applicationIdSuffix = ".dev"` and `versionNameSuffix = "-dev"`;
  - `versionCode 2` / `versionName "0.2.0"`.
- [ ] **Step 2: Verify the missing-key failure.** Run `./gradlew :app:assembleRelease` without the env vars. Expected: FAIL with "release signing not configured".
- [ ] **Step 3: Write `create-release-key.sh`:**
  - refuse to overwrite an existing keystore;
  - generate a 32-char password with `openssl rand -base64 24`;
  - store it with `security add-generic-password -a "$USER" -s animux-release-keystore -w "$pw"`;
  - run `keytool -genkeypair -keystore ~/.android/animux-release.jks -alias animux -keyalg RSA -keysize 4096 -validity 10000 -storepass "$pw" -keypass "$pw" -dname "CN=animux"`;
  - `chmod 600` the keystore;
  - never print the password.
- [ ] **Step 4: Write `build-release.sh`:**
  - read the password with `security find-generic-password -s animux-release-keystore -w`;
  - export the env vars;
  - run `./gradlew :app:assembleRelease`;
  - run `apksigner verify --print-certs` on the output and print the APK path.
- [ ] **Step 5: Run the key script once, then `build-release.sh`.** Expected:
  - `apksigner` shows `CN=animux`;
  - `aapt dump badging` has no `application-debuggable`;
  - `unzip -l` shows `classes.dex` and the Chaquopy assets.
- [ ] **Step 6: Write `proguard-rules.pro`:**
  - keep `com.chaquo.python.**`;
  - keep the app classes reached by name through `PyObject.callAttr` results only if the R8 build fails at runtime;
  - start with Chaquopy's documented rule.

  Then install the release APK on the phone as a test **only after Step 7**.
- [ ] **Step 7: Migrate the phone** (controller step, user in the loop):
  1. Back up with `adb exec-out run-as com.animux.app cat files/library.json > ~/animux-backup/library.json`, and the same for `history.json`. Build `~/animux-backup/animux-biblioteca.json` in the Task 1 format and push it to `/sdcard/Download/`.
  2. **Ask the user**, then `adb uninstall com.animux.app`.
  3. `adb install` the release APK.
  4. The user imports from Ajustes.
  5. Check that the library list matches the backup counts.
- [ ] **Step 8: Verify on the phone.**
  - `adb shell run-as com.animux.app ls` fails with "not debuggable";
  - each of the four modes plays;
  - logcat has no `AnimuxPlayer` lines.
- [ ] **Step 9: Commit:** `build(android): signed release with R8, dev-suffixed debug variant`

### Task 3: Download data layer (pure Kotlin)

**Files:**
- Create: `android/app/src/main/java/com/animux/app/data/downloads/`, containing:
  - `DownloadKey.kt`;
  - `DownloadMeta.kt`;
  - `DownloadQueue.kt`;
  - `DownloadRules.kt`.
- Test: `android/app/src/test/java/com/animux/app/data/downloads/` (`DownloadKeyTest`, `DownloadMetaTest`, `DownloadQueueTest`, `DownloadRulesTest`)

**Interfaces:**
- Produces:
  - `data class DownloadKey(val seriesId: String, val mode: Mode, val episode: String)`, with `val id: String` (`"$seriesId|${mode.name}|$episode"`) and `companion fun parse(id: String): DownloadKey?`. The series id can contain `|`, so split on the **last two** separators.
  - `data class DownloadMeta(seriesId, seriesTitle, mode, episode, subtitlePath, subtitleMime, subtitleLang, audioLang, referer, origin, subtitlesByDefault)`, with `toJson(): ByteArray` and `companion fun fromJson(bytes: ByteArray): DownloadMeta?`.
  - `class DownloadQueue(file: File)`:
    - `entries(): List<QueueEntry>`;
    - `add(keys: List<DownloadKey>, titles: Map<String,String>): Int` (returns the count added, skipping duplicates, capped at 300);
    - `remove(id)`, `removeSeries(seriesId, mode)`, `next(): QueueEntry?`;
    - `markFailed(id, attempts)`, `retry(id)`.
    - It persists by atomic temp-file plus rename, and a corrupt file reads as empty.
  - `data class QueueEntry(val key: DownloadKey, val title: String, val attempts: Int = 0, val failed: Boolean = false)`.
  - `object DownloadRules`, with:
    - `const val MIN_FREE_BYTES = 1_000_000_000L`;
    - `const val MAX_EPISODE_BYTES = 3_000_000_000L`;
    - `const val MAX_QUEUE = 300`;
    - `fun pickVideoHeight(available: List<Int>, hd: Boolean): Int?` (the highest ≤ cap, else the lowest available);
    - `fun canStart(freeBytes: Long) = freeBytes >= MIN_FREE_BYTES`.

- [ ] **Step 1: Write the failing tests.**
  - `DownloadKeyTest.roundTripsIdsWithPipesInTheSeriesId`: `parse("a|b|SUB_ES|12.5")` gives `seriesId "a|b"`, `SUB_ES`, `"12.5"`.
  - `DownloadKeyTest.rejectsUnknownModeOrMissingParts`: `parse("x|NOPE|1")` and `parse("x")` return null.
  - `DownloadMetaTest`: `roundTrip`, and `rejectsGarbage` (`fromJson("{".toByteArray()) == null`).
  - `DownloadQueueTest`:
    - `addSkipsDuplicatesAndCapsAt300`: add 301 keys, `add` returns 300, then adding a duplicate returns 0;
    - `persistsAcrossInstances`;
    - `corruptFileReadsAsEmpty`;
    - `removeSeriesDropsOnlyThatSeriesAndMode`;
    - `nextSkipsFailedEntries`;
    - `retryClearsFailed`.
  - `DownloadRulesTest`:
    - `pickVideoHeight(listOf(360,720,1080), hd=false) == 720`;
    - `pickVideoHeight(listOf(360,720,1080), hd=true) == 1080`;
    - `pickVideoHeight(listOf(1080), hd=false) == 1080`;
    - `pickVideoHeight(emptyList(), false) == null`;
    - `canStart(999_999_999) == false`.
- [ ] **Step 2: Run them.** Expected: compile failure, then stubs, then behavioral RED.
- [ ] **Step 3: Implement.** Use `org.json` (already used by `Json.kt`) for the meta and queue files.
- [ ] **Step 4: Run the Kotlin tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat(android): download keys, queue and rules`

### Task 4: Download engine and foreground service

**Files:**
- Create in `android/app/src/main/java/com/animux/app/data/downloads/`:
  - `DownloadsRuntime.kt`: process singleton holding the `SimpleCache` (`StandaloneDatabaseProvider`, `NoOpCacheEvictor`), the `DownloadManager`, the header `ResolvingDataSource` and the state flows;
  - `DownloadWorker.kt`: the queue loop, behind small interfaces so it runs on the JVM.
- Create: `android/app/src/main/java/com/animux/app/DownloadsService.kt`
- Modify: `AndroidManifest.xml`, `AnimuxApplication.kt`, `data/PythonBridge.kt` (add `subtitle` copy support only if needed)
- Test: `android/app/src/test/java/com/animux/app/data/downloads/DownloadWorkerTest.kt`

**Interfaces:**
- Consumes: Task 3 types, `AnimuxBackend.episode(...)`, `AnimuxBackend.subtitle(...)`, `isHttpsUrl`.
- Produces:
  - `interface MediaDownloader`:
    - `suspend fun download(id: String, stream: Stream, meta: DownloadMeta, hd: Boolean, onProgress: (Long, Float) -> Unit): DownloadOutcome`;
    - `fun remove(id: String)`, `fun completedIds(): Set<String>`, `fun bytesUsed(): Long`.
  - `sealed interface DownloadOutcome { Done; Expired; Failed(message); TooBig; Cancelled }`.
  - `class DownloadWorker(queue, backend, downloader, freeBytes: () -> Long, settings)` with `suspend fun runUntilEmpty()` and `val state: StateFlow<DownloadsState>`.
  - `data class DownloadsState(active: ActiveDownload?, queued: List<QueueEntry>, completed: Set<String>)`.
  - `data class ActiveDownload(id, title, bytes, percent)`.
  - `DownloadsService.enqueue(context, keys, titles)`, `DownloadsService.cancelSeries(context, seriesId, mode)`, `DownloadsService.delete(context, ids)`.

- [ ] **Step 1: Write the failing `DownloadWorkerTest`**, with a fake downloader and `FakeBackend`:
  - `resolvesEachEpisodeJustBeforeDownloading`: there are 2 queued, and the order of backend `episode` calls is interleaved with `download` calls (resolve1, download1, resolve2, download2).
  - `expiredDownloadIsRetriedOnceWithAFreshResolve`: the first outcome is `Expired`, then `Done`. That makes 2 resolves, the entry is completed and not failed.
  - `secondFailureMarksTheEntryFailedAndMovesOn`.
  - `nonHttpsStreamIsRefusedWithoutDownloading`: a stream URL of `http://x/v.mp4` never reaches the downloader, and the entry fails with `"URL de descarga no segura"`.
  - `lowSpaceStopsTheQueueWithAMessage`: with `freeBytes = 500_000_000`, no download happens, the entries stay queued, and `state.message == "poco espacio: libera al menos 1 GB"`.
  - `alreadyCompletedEntriesAreDroppedNotDownloaded`.
  - `subtitleIsCopiedIntoDownloadsSubsAndRecordedInMeta`: the meta `subtitlePath` starts with the subs dir and has no title text in it.
- [ ] **Step 2: Run it.** Expected: compile failure, then stubs, then behavioral RED.
- [ ] **Step 3: Implement `DownloadWorker`.** The 3 GB cap is enforced by the downloader through `onProgress`, which returns `TooBig`.
- [ ] **Step 4: Implement `DownloadsRuntime` plus the Media3 `MediaDownloader`:**
  - use `DownloadHelper.forMediaItem(...)`, then clear the track selections and select the video track from `pickVideoHeight`, all audio and all text;
  - `DownloadRequest` gets `data = meta.toJson()` and `id`;
  - `DownloadManager.addDownload`, then wait in `onDownloadChanged` for COMPLETED or FAILED;
  - treat HTTP 403/404/410 as `Expired`;
  - the header `ResolvingDataSource` adds the **active** meta's Referer and Origin to every request (safe because there is one parallel download);
  - `setRequirements` comes from settings.
- [ ] **Step 5: Implement `DownloadsService`:**
  - foreground `dataSync`, not exported;
  - the notification channel is "descargas", with `VISIBILITY_PRIVATE`, a public version that reads "animux · descargando", progress, and a "cancelar" action;
  - it runs `worker.runUntilEmpty()` and then calls `stopSelf()`;
  - add the manifest permissions and the service entry;
  - `AnimuxApplication` starts the service on launch if the queue has non-failed entries.
- [ ] **Step 6: Run the tests and the build.** Run the Kotlin test command. Expected: PASS, and `assembleDebug` succeeds.
- [ ] **Step 7: Commit:** `feat(android): download queue worker and foreground service`

### Task 5: Offline playback

**Files:**
- Modify: `ui/player/PlaybackEngine.kt` (add `downloadId: String = ""` to `PlaybackRequest`), `ui/player/AnimuxPlayer.kt`, `ui/player/PlayerViewModel.kt`, `ui/Nav.kt`
- Test: `PlayerViewModelTest`

**Interfaces:**
- Consumes: `DownloadsRuntime`, through a small `interface OfflineCatalog { fun meta(id: String): DownloadMeta?; fun episodes(seriesId: String, mode: Mode): List<String> }`. It returns completed downloads only, sorted with `animux_library`'s episode order (numeric, then text).
- Produces: `PlayerViewModel(..., offline: OfflineCatalog = OfflineCatalog.NONE)`.

- [ ] **Step 1: Write the failing tests:**
  - `downloadedEpisodePlaysWithoutResolveOrProxy`: the backend `episode` and `proxyStart` are never called, and the engine gets `downloadId == "<id>|SUB_ES|3"` with the meta's subtitle path and `subtitlesByDefault`.
  - `offlineNextOffersOnlyDownloadedEpisodes`: the backend `episodes` reply is an `Err` ("sin conexión"), the downloaded list is `["1","2","4"]`, and when playing 2, `next == "4"`.
  - `notDownloadedAndResolveFailsShowsOfflineMessage`: the error contains `"sin conexión y sin descarga"` when the backend reply message contains `"timed out"`, `"Network"` or `"Unable to resolve host"`.
  - `progressIsStillReportedForOfflinePlayback`.
- [ ] **Step 2: Run them.** Expected: behavioral RED after stubs.
- [ ] **Step 3: Implement:**
  - in `AnimuxPlayer`, when `downloadId` is set, build the `MediaItem` from `downloadIndex.getDownload(id)!!.request.toMediaItem()`, with `CacheDataSource.Factory().setCache(cache).setUpstreamDataSourceFactory(http).setCacheWriteDataSinkFactory(null)`, plus the local subtitle;
  - in `PlayerViewModel`, check `offline.meta(id)` before `streamFor`;
  - `numbers` falls back to `offline.episodes(...)` when `episodes()` fails.
- [ ] **Step 4: Run the Kotlin tests.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat(android): play downloaded episodes without network`

### Task 6: Download UI (Episodios, Biblioteca, Ajustes)

**Files:**
- Modify: `ui/episodes/EpisodesScreen.kt`, `ui/episodes/EpisodesViewModel.kt`, `ui/library/LibraryScreen.kt`, `ui/library/LibraryViewModel.kt`, `ui/settings/SettingsScreen.kt`, `data/Settings.kt` (add `mobileData: StateFlow<Boolean>` and `hdDownloads: StateFlow<Boolean>` with setters, both default `false`), `test/FakeSettings.kt`
- Test: `EpisodesViewModelTest`, `LibraryViewModelTest`, `SettingsViewModelTest`

**Interfaces:**
- Consumes:
  - `DownloadsState` (Task 4), through `interface DownloadsGateway { val state: StateFlow<DownloadsState>; fun enqueue(keys, titles); fun delete(ids); fun cancelSeries(seriesId, mode); fun bytesUsed(): Long }`;
  - in production this is backed by `DownloadsService` and `DownloadsRuntime`; in tests by a fake.

- [ ] **Step 1: Write the failing tests:**
  - `EpisodesViewModelTest`:
    - `downloadAllEnqueuesEveryEpisodeInTheCurrentMode`: the keys are in list order;
    - `downloadUnwatchedSkipsWatchedEpisodes`;
    - `cellStateReflectsQueueActiveAndCompleted`: the states are `Queued`, `Active(37)`, `Done` and `Failed`;
    - `deleteDownloadCallsGatewayWithThatId`.
  - `LibraryViewModelTest`:
    - `descargasTabGroupsCompletedBySeriesWithoutNetwork`: the library and backend replies are `Err`, and the tab still lists the series from the gateway and metas;
    - `deleteSeriesCancelsActiveAndRemovesAll`.
  - `SettingsViewModelTest`:
    - `togglesPersistMobileDataAndHd`;
    - `deleteAllAsksConfirmationThenDeletesEveryCompletedAndQueuedId`.
- [ ] **Step 2: Run them.** Expected: behavioral RED after stubs.
- [ ] **Step 3: Implement the UI:**
  - **Episodios:**
    - long-press on a cell opens a small menu, "descargar" / "borrar descarga" / "reintentar descarga";
    - the header action "↓ descargar" offers "todos · sin ver";
    - each cell shows its state glyph: `↓` queued, `37%` active, `⤓` done (green), `!` failed;
    - the first enqueue on Android 13+ asks for `POST_NOTIFICATIONS` once, through `rememberLauncherForActivityResult(RequestPermission())`, and a denial does not block the download.
  - **Biblioteca:**
    - a new tab, "descargas", with the empty copy `"$ nada descargado · mantén presionado un episodio para descargarlo"`;
    - one row per series, "título · modo · N eps · X.X GB", that expands to its episodes;
    - tapping an episode plays it;
    - an active and queued block on top, with "cancelar".
  - **Ajustes:**
    - rows "descargar con datos móviles", "descargas en 1080p", "espacio usado: X.X GB" and "borrar todas las descargas", the last one confirmed with "sí / no".
- [ ] **Step 4: Run the Kotlin tests and the build.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat(android): download controls in episodios, biblioteca and ajustes`

### Task 7: Phone verification, security docs, README

**Files:**
- Modify:
  - `docs/security/SECURITY_AUDIT.md`: SEC-14 status, plus a new entry for the download feature;
  - `docs/security/SECURITY_CHECKLIST.md`: permissions, foreground service, storage;
  - `docs/security/THREAT_MODEL.md`: assets and flows for downloads and backup;
  - `README.md` (Android: downloads, backup, release script).

- [ ] **Step 1: Install the dev build** (`com.animux.app.dev`) and verify on the phone:
  - download 1 episode in each mode;
  - download "sin ver" for a 3-episode range, then cancel one mid-way;
  - turn on airplane mode, play a downloaded episode, let auto-next reach the next downloaded one, and confirm progress is saved;
  - open a non-downloaded one and see "sin conexión y sin descarga";
  - delete a series and see "espacio usado" drop;
  - check the lock-screen notification shows no title.
- [ ] **Step 2: Build the release** with `build-release.sh`, install it over the migrated release with `adb install -r`, and repeat the airplane-mode check once.
- [ ] **Step 3: Update the security docs and README:**
  - justify each new permission;
  - record the test evidence;
  - SEC-14 becomes Corregido, with evidence from Task 2 Step 8.
- [ ] **Step 4: Run both test suites.** Expected: green, except the known AniDB failure.
- [ ] **Step 5: Commit:** `docs: downloads, backup and release build`
