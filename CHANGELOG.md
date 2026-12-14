
# Changelog

## [Unreleased] - animux

Upstream base: pystardust/ani-cli

### Added
- **Miruro as the first English source** — `miruro.cx` serves HLS with English
  `.vtt` softsubs and English dub without a browser challenge. English routing
  is now Miruro → AniZone → Gogoanime; IDs are `miruro:<id>`.
- **Smooth playback on slow CDNs** — HLS streams play in mpv/IINA through a
  local prefetch proxy (`anime-extractor hls-proxy`) that downloads upcoming
  segments in parallel; measured ~4x faster on a throttled AniZone CDN with
  identical bytes. `ANIMUX_HLS_PREFETCH=0` disables it.
- **Speed-aware source selection** — before playback, three segments are
  downloaded in parallel and compared to the stream's real bitrate; slow CDNs
  make Animux try up to two more sources at the same quality.
  `ANIMUX_SPEED_CHECK=0` disables it.
- **Fastest server per source** — a source's servers are resolved and measured
  at once and the highest quality that keeps up wins. On 2026-12-13 JKAnime's
  720p server streamed at 60-97x while its 1080p servers stalled at 0.2-0.5x;
  episodes now start in 4-8 s on the server that does not stall, instead of
  ~15 s on one that did. Direct files are measured too, and a CDN that sends
  nothing in time counts as 0x, and so does a playlist that does not answer in
  time (it used to pass as "sin medir").
- **Titles spaced differently match** — "Re:Monster" now finds AnimeAV1's
  "Remonster" (same name once spaces and punctuation go; season, year and type
  must still agree).
- **A title inside another is another work** — "Monster" no longer matches
  "Re:Monster" (0.69 before), nor "Overlord" "Overlord II", nor a plain title its
  "Season 2" or "7th Season". Extra words like "TV", "Season 1" or a year still
  match.

### Changed
- **Origin header is explicit** — the prefetch proxy no longer derives `Origin`
  from the `Referer`; sources pass it (`origin >` in extractor output) and it
  reaches the speed probe, the proxy, mpv and IINA only when set.
- **Large player buffer by default** — the default and stable profiles now give
  mpv and IINA (previously mpv only, stable only) a 10-minute / 512 MiB
  read-ahead buffer and wait for 5 s of buffer before resuming after a stall.
- **Stable profile probes media, not playlists** — HLS candidates are measured
  by downloading segments instead of the few-KB playlist text.

### Removed
- **AniDB as an active source** — anidb.app shut down (every path redirects to
  an app landing page); English routing is now AniZone → Gogoanime and saved
  `anidb:` IDs resolve by title.

### Added (earlier)
- **AniDB current frontend extractor** — English sub/dub now uses AniDB as the primary source via `/browse?q=...`, `/api/frontend/anime/<id>/episodes`, and `/api/frontend/episode/<id>/languages`, with Cloudflare-aware transport and Gogoanime fallback.
- **Manual episode-server selection** — list sanitized embed candidates with
  `--list-servers`, select one with `--server`, or switch servers from the
  playback menu while preserving episode, language, mode, and quality.
- **Normalized server candidates** — source, stable IDs, readable labels,
  resolution metadata, priority, status, and failure information are separated
  from final stream resolution; `auto` remains the default.
- **Local doctor** — `animux --doctor` checks dependencies, helper discovery,
  configured player, state/cache paths, and configuration without streaming.
- **Personal anime library** — Watching, Watch later, Completed, Favorites,
  Dropped, and All anime views backed by a separate atomic `library.json` file.
- **Episode progress tracking** — successful playback/download records watched
  episodes, last episode, known totals, and automatically completes the last
  known episode without modifying the existing `ani-hsts` format.
- **Library cover previews** — highlighted library entries reuse the existing
  cover cache and terminal renderer, with textual metadata fallback.
- **Search-result quick actions** — save or classify an anime before fetching
  episodes; `-S`/`-e` non-interactive paths remain direct.
- **Two-column episode browser** — episodes on the left, cover art on the right (50/50 fzf split)
- **Two-column main menu** — menu options on the left, ASCII art on the right
- **HD cover art** via Kitty graphics protocol using `chafa` (Ghostty, Kitty, WezTerm, iTerm2)
- **Floyd-Steinberg dithered fallback** — smooth 256-color ANSI block art for legacy terminals
- **Lanczos downscaling** in ffmpeg for sharper cover art at any size
- **Dynamic terminal sizing** — cover art auto-scales using `stty size`
- **JKanime support** — Spanish subtitles source added to main menu
- **Provider fallback expansion** — Spanish subtitles now use JKanime →
  AnimeFLV → AnimeFenix → TioAnime → AnimeAV1; Spanish dub uses MonosChinos →
  AnimeFLV → AnimeAV1.
- **English source routing** — AniDB is primary for English sub/dub and falls
  back to Gogoanime for empty searches and unresolved episodes.
- **Language-aware extractor CLI** — `search`, `episodes`, and `episode` accept
  `--lang en|es` while defaulting to Spanish for compatibility.
- **Graphics cleanup** — cover images are cleared instantly on Esc or episode selection (no lingering)
- **Custom start screen** — `menuPixelArt.txt` logo (box-drawing) + `asciiArt.txt` side panel
- **Search text visibility fix** — migrated fzf colors to 256-color palette indexes; explicit `query:253`

### Changed
- `ui_render_cover` rewrote renderer from simple quantizer to full dithered pipeline
- `fzf_command` preview now cascades: chafa → wezterm imgcat → kitty icat → imgcat → ANSI dither
- `ui_builtin_art` split into logo-only mode (for fzf header) and full mode (logo + braille art)
- `ui_main_header` now uses logo-only to keep fzf header compact and menu items visible
- `ui_scale_braille_art` regex now accepts any variable name before `"""` (not just `logo`)
- The installer now deploys and permissions the complete `extractors/` package.

### Attribution

- Based on [pystardust/ani-cli](https://github.com/pystardust/ani-cli), licensed under GPL-3.0.


