
# Animux

![Animux image](.assets/animux.png)

A polished terminal anime browser/player with English and Spanish modes, source fallback, keyboard navigation, cover previews, and macOS/Linux-friendly playback.

Animux is a customized and extended project originally based on [pystardust/ani-cli](https://github.com/pystardust/ani-cli). It keeps the same GPL-3.0 license while adding its own interface, source routing, Spanish subtitle/dub support, extractor-backed fallback behavior, and quality-of-life improvements.

> Animux does not host, upload, or distribute media files. It only provides a terminal interface for browsing and opening publicly available sources.

## Table of Contents

- [Preview](#preview)
- [Features](#features)
- [Source routing](#source-routing)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Install](#install)
- [Usage](#usage)
- [Options](#options)
- [Keyboard controls](#keyboard-controls)
- [Provider override](#provider-override)
- [Configuration](#configuration)
- [Data locations](#data-locations)
- [Installed layout](#installed-layout)
- [ASCII art](#ascii-art)
- [Development](#development)
- [Android](#android)
- [Security](#security)
- [Uninstall](#uninstall)
- [Credits](#credits)
- [License](#license)
- [Legal disclaimer](#legal-disclaimer)

---

## Preview

![Animux preview image](.assets/animux-preview.png)

![Animux preview gif](.assets/animux-preview-gif.gif)

---

## Features

* Terminal-first anime browser/player
* English subtitle mode
* Spanish subtitle mode
* Dub mode where available
* Sequential Spanish source fallback
* Interactive `fzf` TUI
* Keyboard-first navigation
* Back navigation with `Esc`
* Continue watching / history support
* Personal anime library with progress, favorites, completed, and dropped states
* Cached search and episode metadata for faster repeated browsing
* HD cover previews in episode menus
* Random bundled ASCII art in the main menu
* macOS and Linux support
* POSIX shell entrypoint
* Python-backed internal extractor for Spanish and English fallback sources
* Installer and uninstaller scripts

---

## Source routing

Animux automatically chooses the best internal source based on the selected mode.

### English subtitles

English mode uses Miruro (`miruro.cx`) first for both subtitles and English
dub: it serves HLS streams with English `.vtt` softsubs without a browser
challenge. Subtitled episodes prefer softsub servers, then hardsub servers;
servers that do not answer are skipped. AniZone (VARYG HLS, English softsubs,
multi-audio) is the second source, and Gogoanime the last fallback.

```text
English subtitles/dub → Miruro → AniZone → Gogoanime
```

Some Miruro servers require an exact `Origin` header and others reject any
`Origin`; Animux forwards it to mpv, IINA and the prefetch proxy only when the
server asks for it.

AniDB (`anidb.app`) shut down in December 2026 and now redirects every page to
an app landing page, so it is no longer queried. Saved `anidb:` entries in
history and the library still play: they are resolved by title through the
active sources.

AniDB requests prefer ani-cli-compatible `curl-impersonate` wrappers when
available, then `curl-cffi --impersonate chrome`, and finally ordinary `curl`.

### Spanish subtitles

Spanish subtitle search uses sequential fallback. Animux stops at the first source that returns results.

```text
Spanish subtitles → JKanime → AnimeAV1 → AnimeFLV → AnimeFenix → TioAnime
```

AnimeAV1 tries the servers that answer quickly first (yourupload, mp4upload), then Zilla and the rest.

### Spanish dub mode

Dub search starts with AnimeAV1, the source that resolved dubbed episodes most reliably in the last check (2026-12).

```text
Spanish dub → AnimeAV1 → MonosChinos → AnimeFLV
```

This avoids duplicate search entries and keeps the result list focused.

---

## How it works

```text
Search query
    ↓
Mode selection
    ↓
Provider/source routing
    ↓
Anime results
    ↓
Episode list
    ↓
Episode selection
    ↓
Embed/source extraction
    ↓
Quality selection
    ↓
Playback or download
```

For a more detailed scraping overview, see the flow diagram:

![Animux scraping flow](.assets/animux-scraping-flow.png)

---

## Requirements

Animux requires:

* `curl`
* `fzf`
* `mpv`
* `ffmpeg`
* `perl`
* `openssl`
* `python3`

Optional:

* `chafa` for richer terminal image previews
* `ani-skip` for intro skipping with `mpv`
* `vlc` if using VLC playback
* `iina-cli` if using IINA on macOS

### macOS

Install dependencies with Homebrew:

```sh
brew install curl fzf mpv ffmpeg perl openssl python chafa
```

IINA users should install IINA separately and make sure `iina-cli` is available.

### Linux

Debian/Ubuntu:

```sh
sudo apt update
sudo apt install curl fzf mpv ffmpeg perl openssl python3
```

Fedora:

```sh
sudo dnf install curl fzf mpv ffmpeg perl openssl python3
```

Arch Linux:

```sh
sudo pacman -S curl fzf mpv ffmpeg perl openssl python
```

---

## Install

### One-command install

```sh
curl -fsSL https://raw.githubusercontent.com/MarcoAnotino/animux/main/install.sh | sh
```

### Install from source

```sh
git clone https://github.com/MarcoAnotino/animux.git
cd animux
./install.sh
```

### Local install without sudo

```sh
PREFIX="$HOME/.local" ./install.sh
```

Add the local binary directory to your shell configuration if needed:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

The installer automatically selects a suitable prefix:

* `/opt/homebrew` on Apple Silicon when available
* `/usr/local` when writable
* `$HOME/.local` as a fallback

Any explicit `PREFIX` is respected.

---

## Usage

Start the interactive menu:

```sh
animux
```

Search with Spanish subtitles:

```sh
animux -L es "one piece"
```

Search with English subtitles:

```sh
animux -L en "demon slayer"
```

Continue watching from history:

```sh
animux -c
```

Request dubbed media where available:

```sh
animux --dub -L es "dragon ball"
```

Select a specific result and episode:

```sh
animux -L es -S 1 -e 1 "frieren"
```

List the embeds exposed by that episode without resolving final stream URLs:

```sh
animux -L es -S 1 -e 3 --source animeflv --list-servers "frieren"
```

List sites that contain that exact episode, then select a site and one of its
qualified embed IDs:

```sh
animux -L es -S 1 -e 3 --list-sources "frieren"
animux -L es -S 1 -e 3 --source animeflv "frieren"
animux -L es -S 1 -e 3 --source animeflv --server animeflv:voe "frieren"
ANIMUX_SERVER=auto animux -L es "one piece"
```

A **source** is a site such as AnimeFLV, a **server** is an episode embed such
as Voe or MP4Upload, and **quality** is a stream variant such as 720p.
The playback menu exposes these as separate `change source` and `change
server` actions. `change source` verifies the current episode at all compatible
sites; `change server` only changes an embed inside the active site.

`--source` selects a site, while `--server` selects an embed. A simple server ID
is accepted only when it has one match; otherwise Animux reports the available
qualified IDs such as `animeflv:voe`. `-P` remains a compatibility alias:
source IDs map to `--source`, while `allanime` and `python-extractor` retain the
legacy backend override meaning.

The optional stable streaming profile probes only a small bounded byte range
from at most a few automatically selected candidates. It does not run for a
manual server and never persists stream URLs:

```sh
animux --stream-profile default "frieren"
animux --stream-profile stable -q stable "frieren"
animux --stream-profile stable -q 720p "frieren"
```

`default` and `stable` both give mpv and IINA a large read-ahead buffer
(10 minutes / 512 MiB by default, see `ANIMUX_CACHE_SECS`,
`ANIMUX_READAHEAD_SECS`, `ANIMUX_DEMUXER_MAX_BYTES`) and wait for 5 seconds of
buffer before resuming after a stall, instead of stuttering every few seconds.
mpv options are added only when `mpv --list-options` reports support; IINA
receives them as `--mpv-*` options. `low-latency` adds none.

### Smooth playback on slow CDNs

Many anime CDNs cap the speed of each connection below the stream's bitrate,
while players download HLS segments one at a time. Animux therefore:

* plays HLS streams in mpv/IINA through a local prefetch proxy on `127.0.0.1`
  that downloads the next segments in parallel (same bytes, same quality;
  memory only; it exits after 15 idle minutes). Disable with
  `ANIMUX_HLS_PREFETCH=0`.
* measures, before playback, how fast each stream downloads compared to its
  real bitrate: three HLS segments in parallel, or a direct file (mp4) over one
  connection as the player reads it. A source's servers (up to four) are
  resolved and measured at the same time, and the highest-quality one that
  keeps up (at least 1.2x its bitrate) wins; when none does, it tries up to two
  more sources and keeps the fastest, and after 8 s it stops searching and
  plays the best one found. A CDN that sends nothing while it is measured
  counts as 0x. A measurement stops as soon as a server is clearly fast enough
  (1.5x after 0.75 s), so a smooth 1080p server is not passed over for a faster
  720p one. A web-player fallback never replaces a native stream. Disable
  with `ANIMUX_SPEED_CHECK=0` (then the first server to answer is used).
 Explicit numeric quality remains
unchanged. Detached players can only be verified as successfully launched;
that is not confirmation that playback continued.

Download instead of play:

```sh
animux -d -L es "one piece"
```

---

## Options

```text
-L, --language en|es        Select subtitle language
-P, --provider PROVIDER     Force an internal provider
-S, --select-nth INDEX      Select the nth search result
-e, --episode EPISODE       Select an episode or episode range
-r, --range RANGE           Select an episode range
-q, --quality QUALITY       Preferred stream quality
    --stream-profile PROFILE default, stable, or low-latency
    --source SOURCE_ID       Select a site/source (default: auto)
    --list-sources           Check the episode across compatible sites
    --server SERVER_ID      Select an episode embed (default: auto)
    --list-servers          List episode embeds and exit
    --doctor                Run local dependency and path checks
-c, --continue              Continue from watch history
-d, --download              Download instead of playing
-D, --delete                Delete history
-l, --logview               Show logs
-v, --vlc                   Use VLC
-V, --version               Show version
-h, --help                  Show help
    --dub                   Request dubbed media
    --rofi                  Use rofi instead of fzf
    --dmenu                 Use dmenu instead of fzf
    --skip                  Enable intro skipping with mpv
    --no-detach             Keep the player attached
    --exit-after-play       Exit after playback
```

Run the full help page:

```sh
animux --help
```

---

## Keyboard controls

```text
Enter    Select
Esc      Back
Ctrl+C   Quit
Tab      Multi-select
```

After playback starts, the menu distinguishes `change source`, `change server`,
`retry current source`, and `return to automatic source`. If a source exposes
one embed, Animux directs the user to `change source`. Esc leaves the current
selection unchanged. A failed manual source or server does not silently select
another one and does not update history or library progress.

---

## Personal anime library

Open `LIBRARY  My anime list` from the main menu to:

* save shows for later
* track watched episodes and resume progress
* mark anime as completed or dropped
* keep favorites independently of watch status
* browse Watching, Watch later, Completed, Favorites, Dropped, or All anime
* see the selected anime cover and metadata in the library preview

Selecting a search result opens quick actions before the episode list. Commands
that already specify a result or episode with `-S`/`-e` continue directly, and
successful playback or downloads still update library progress.

---

## Provider override

Most users do not need this. Animux chooses a source automatically based on the selected language/mode.

```sh
animux -P allanime -L en "frieren"
animux -P python-extractor -L es "one piece"
```

The standalone helper also accepts an explicit language. Omitting `--lang`
remains equivalent to `--lang es`.

```sh
./anime-extractor search --lang es "frieren"
./anime-extractor search --lang es --dub "dragon ball"
./anime-extractor search --lang en "solo leveling"
./anime-extractor servers --lang es animeflv:SERIES-ID 3 "Frieren"
./anime-extractor episode --lang es --source animeflv --server animeflv:voe animeflv:SERIES-ID 3 "Frieren"
```

`servers` prints sanitized TSV rows: candidate ID, server ID, label, source,
status, and priority. It never prints iframe URLs or query tokens. The legacy
`episode` output is unchanged unless `--server` is supplied.

Legacy provider aliases are kept for compatibility where possible.

---

## Configuration

Animux uses the `ANIMUX_*` environment namespace.

Common variables:

```text
ANIMUX_PROVIDER
ANIMUX_CACHE
ANIMUX_PLAYER
ANIMUX_DOWNLOAD_DIR
ANIMUX_QUALITY
ANIMUX_SOURCE
ANIMUX_SERVER
ANIMUX_STREAM_PROFILE
ANIMUX_CACHE_SECS
ANIMUX_READAHEAD_SECS
ANIMUX_DEMUXER_MAX_BYTES
ANIMUX_NETWORK_TIMEOUT
ANIMUX_HLS_PREFETCH
ANIMUX_SPEED_CHECK
ANIMUX_LOG
ANIMUX_HIST_DIR
ANIMUX_LIBRARY_FILE
ANIMUX_LIBRARY_ART
ANIMUX_LIBEXEC_DIR
ANIMUX_SHARE_DIR
ANIMUX_BUILTIN_ART
ANIMUX_ASCII_ART
ANIMUX_ASCII_ART_DIR
ANIMUX_RANDOM_ASCII_ART
ANIMUX_NO_HEADER
ANIMUX_HEADER
ANIMUX_EPISODE_ART
ANIMUX_EPISODE_ART_SIZE
```

Legacy `ANI_CLI_*` variables are also supported as fallbacks for compatibility with existing setups.
This includes `ANI_CLI_SOURCE`, `ANI_CLI_SERVER`, and
`ANI_CLI_STREAM_PROFILE`; `auto`/`default` remain the defaults.

Search results are cached for 6 hours and episode lists for 24 hours. Disable
these metadata caches for a run with:

```sh
ANIMUX_CACHE=0 animux -L es "one piece"
```

`ANI_CLI_CACHE=0` remains supported as a legacy fallback. Final playback URLs,
resolved embeds, and direct streams are never cached.

Example:

```sh
ANIMUX_PLAYER=debug animux -L es -S 1 -e 1 "one piece"
```

Debug output may contain final playback URLs. Treat it as sensitive and redact
it before sharing; normal server menus, doctor output, and logs stay sanitized.

Legacy example:

```sh
ANI_CLI_PLAYER=debug animux -L es -S 1 -e 1 "one piece"
```

Run local diagnostics without contacting an anime site:

```sh
animux --doctor
```

The doctor checks Python, curl, Perl, OpenSSL, optional menu/media tools, the
configured player, helper discovery, state/cache permissions, and basic
configuration syntax. Writable-path checks create a temporary probe and remove
it together with any directories created solely by the diagnostic.

---

## Data locations

History is stored at:

```text
${XDG_STATE_HOME:-$HOME/.local/state}/animux/ani-hsts
```

The personal library is stored separately at:

```text
${XDG_STATE_HOME:-$HOME/.local/state}/animux/library.json
```

Writes use an atomic temporary-file replacement. Invalid JSON is reported and
left untouched. `ani-hsts` remains the source for the existing history and
Continue watching flows.

Cached search metadata, episode lists, and art are stored under:

```text
${XDG_CACHE_HOME:-$HOME/.cache}/animux
```

Search and episode metadata use the `search/` and `episodes/` subdirectories.

On first use, Animux can copy an existing `ani-cli/ani-hsts` history file when the new Animux history file does not exist. The original history file is not removed.

---

## Installed layout

```text
$PREFIX/bin/animux
$PREFIX/libexec/animux/anime-extractor
$PREFIX/libexec/animux/animux-library
$PREFIX/libexec/animux/extractor.py
$PREFIX/libexec/animux/extractors/*.py
$PREFIX/share/animux/menuPixelArt.txt
$PREFIX/share/animux/asciiArt.txt
$PREFIX/share/animux/ascii/*.txt
$PREFIX/share/man/man1/animux.1
```

In a source checkout, bundled ASCII art lives in:

```text
assets/ascii/
```

---

## ASCII art

Animux ships with a small collection of ASCII art files for the main menu. By default, one is selected randomly on each run.

Disable random art:

```sh
ANIMUX_RANDOM_ASCII_ART=0 animux
```

Use a custom art file:

```sh
ANIMUX_ASCII_ART=/path/to/art.txt animux
```

Use a custom art directory:

```sh
ANIMUX_ASCII_ART_DIR=/path/to/ascii animux
```

Disable remote art:

```sh
ANIMUX_REMOTE_ART=0 animux
```

Disable episode cover previews:

```sh
ANIMUX_EPISODE_ART=0 animux
```

Disable only library cover previews:

```sh
ANIMUX_LIBRARY_ART=0 animux
```

---

## Development

Run Animux directly from a source checkout:

```sh
./animux
```

Run basic validation:

```sh
make check
```

Validate Python extractor files:

```sh
python3 -m py_compile extractor.py test_spanish_sources.py
python3 test_spanish_sources.py
```

Run extractor tests:

```sh
python3 -m unittest test_animeflv_extractor.py test_extractor.py
```

No Bash-specific shell features are required for the main entrypoint.

---

## Android

An Android app (`android/`, package `com.animux.app`) reuses the same extractors and shares the library schema. It is for personal use and is installed by sideloading only.

Requirements: Android Studio's bundled JBR or any JDK 17+, the Android SDK with platform 37.1, and a phone with USB debugging enabled.

Build the debug APK:

```sh
cd android && ./gradlew :app:assembleDebug
```

On macOS, if Gradle cannot find Java, point it to Android Studio's runtime:

```sh
JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home" ./gradlew :app:assembleDebug
```

Install on the connected phone. The debug build is a separate app (`com.animux.app.dev`, shown as "animux dev"), so it installs next to the release one:

```sh
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

### Release build

The release build is minified with R8, not debuggable, and signed with your own key. The key lives outside the repository; its password is kept in the macOS Keychain.

```sh
android/scripts/create-release-key.sh   # once: ~/.android/animux-release.jks + Keychain entry
android/scripts/build-release.sh        # prints the signed APK path
adb install -r <printed path>
```

Without the key's environment variables, Gradle refuses to build a release instead of signing it with the debug key. Keep a backup of the keystore and its Keychain entry. If you lose them, the next version will not install over the current one.

### Inicio

Below "continuar", Inicio shows what is new:

- **últimos episodios** (sub es only): the episodes that just came out on JKAnime (AnimeAV1 if it fails), marked "nuevo" when they are from today. Tap one to play it.
- **en emisión**, **tendencias** and **próximos estrenos**, from AniList. Tap a title to search it in Buscar.

The lists are kept for 30 minutes. On opening, the saved ones (up to a day old) show at once and fresher ones replace them when they arrive; offline the saved ones stay, or the sections are hidden. "continuar" and "historial" never wait for them.

When the app starts, its logo stays on screen until Inicio has its sections, for at most 4 seconds, so it does not open on an empty Inicio (before Android 12, which has no system logo, a dark screen).

### Offline downloads

Long-press an episode in Episodios to download it, or use "↓ descargar" for the whole series ("todos") or only the episodes you haven't watched ("sin ver"). Downloaded episodes play without a network, from Episodios or from Biblioteca › descargas. Next and previous then move through the downloaded episodes.

- Videos stay inside the app's private storage. They don't appear in the gallery and aren't backed up.
- Downloads use Wi-Fi only and 720p by default. Ajustes has "descargar con datos móviles" and "descargas en 1080p".
- Before each episode at least 1 GB must be free. An episode over 3 GB is dropped, and at most 300 episodes can be queued.
- Ajustes shows the space used and has "borrar todas las descargas".
- A notification shows progress and has "cancelar". On the lock screen it reads only "animux · descargando".

### Library backup

Ajustes › biblioteca exports your library and watch history to a JSON file you choose, and imports one back after a "sí / no" confirmation. Use it before uninstalling, or to move to another phone.

---

## Security

Provider pages, playlists and URLs are treated as untrusted input. In practice:

- mpv, IINA, flatpak mpv and syncplay are launched with TLS certificate
  verification on (`--tls-verify=yes`; mpv's own default is off). A CDN with
  an invalid certificate fails instead of playing.
- Provider values reach the player as single quoted arguments; stream,
  subtitle and referer URLs must be one-line `http(s)` URLs.
- The local HLS proxy fetches only public `http(s)` URLs, caps response
  sizes and serves paths that carry a random secret.
- Watch history (`ani-hsts`) is owner-only (`0600`).
- The Android app excludes its library and history from cloud backup and
  device transfer, and logs player diagnostics only in debug builds.
- Android downloads accept only https URLs and stay in app-private storage.
  They have free-space, size and queue caps, and run in a non-exported
  foreground service.

The full audit, threat model, control checklist and remediation plan are in
[`docs/security/`](docs/security/SECURITY_AUDIT.md).

---

## Uninstall

### One-command uninstall

```sh
curl -fsSL https://raw.githubusercontent.com/MarcoAnotino/animux/main/uninstall.sh | sh
```

### Uninstall from source

```sh
./uninstall.sh
```

Use the same `PREFIX` supplied during installation if you installed to a custom prefix.

Cache, history, and the personal library are intentionally preserved.

---

## Credits

Animux is based on [pystardust/ani-cli](https://github.com/pystardust/ani-cli), licensed under GPL-3.0.

This project started from that foundation and has been modified with:

* redesigned terminal interface
* improved interactive navigation
* language-first mode selection
* Spanish subtitle support
* dub mode support where available
* sequential Spanish source fallback
* extractor-backed Spanish provider routing
* HD cover previews
* bundled ASCII art support
* install/uninstall flow improvements
* macOS/Linux packaging improvements

Thanks to the original `ani-cli` project and its contributors for the foundation that made this project possible.

See [LICENSE](LICENSE) for the full GPL-3.0 license text.

---

## License

Animux is distributed under the GNU General Public License v3.0.

Because this project is based on `ani-cli`, it keeps the same license and includes attribution to the original project.

---

## Legal disclaimer

Animux does not host, upload, store, or distribute media files.

It is a terminal interface for browsing and opening publicly available sources. Users are responsible for complying with applicable laws and the terms of service of any websites or providers they access.

Animux is not affiliated with, endorsed by, or officially connected to any anime provider, streaming website, or media distributor.


