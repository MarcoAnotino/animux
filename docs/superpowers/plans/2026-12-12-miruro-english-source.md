# Miruro English Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Miruro (`miruro.cx`) as the first English source (Miruro → AniZone → Gogoanime) in the shared Python extractor package, so English playback no longer depends on passing Cloudflare, for desktop now and for the Android app later.

**Architecture:** A pure parser module turns Miruro's SvelteKit page payload (JS object literals, not JSON) into Python data; a `MiruroExtractor` uses it to implement the standard extractor interface. Streams that need an `Origin` header carry it explicitly through the result, the speed probe, the HLS prefetch proxy, `extractor.py` output and the `animux` shell.

**Tech Stack:** Python 3 standard library only (`urllib`, `re`, `json`, `dataclasses`), `unittest`; POSIX `sh` for `animux`.

**Spec:** `docs/superpowers/specs/2026-12-12-animux-android-design.md` (sections "Fuentes en inglés", "Fase 0"). Plan 1 of 3; plans 2 (Android phase 0) and 3 (full app) are written after this one lands.

## Global Constraints

- English order, desktop and mobile: **Miruro → AniZone → Gogoanime** (`SOURCE_ORDER[("en", False)]` and `[("en", True)]`).
- No `subprocess` in new Python code (it must run unchanged under Chaquopy on Android).
- Base URL `https://miruro.cx`; search `GET /search?q=<query>`; episode page `GET /watch/<miruro_id>/x?ep=<n>` (the Miruro id, not the AniList id: the AniList form returns 404).
- User-Agent for Miruro requests: `BaseAnimeExtractor.user_agent` (Chrome 124 string already used by the package, same as ani-cli).
- IDs are `miruro:<miruro_id>`.
- `Origin` is sent **only** when the server's `headers` give one, normalized to exactly `scheme://host` (no path, no trailing slash): with a trailing slash the CDN answers 403; for servers without `Origin` (e.g. megaplay referer), sending one also answers 403.
- Mode → Miruro track: sub → `ssub` (softsub, English `.vtt`) then `sub` (hardsub); dub → `dub`. `audio_lang`: `ja` for sub, `en` for dub.
- Parsing logic may follow ani-cli's `miruro_*` functions (GPL-3, same license as animux).
- Baseline: branch `feat/smooth-streaming-android-prep`; `python3 -m unittest discover -s tests` must stay at today's state (all pass except the pre-existing failure `test_anidb_uses_japanese_audio_for_sub_and_english_for_dub`).

## Review Focus

- Subtitles hoisted into a variable (`subtitles:c` with `c[0]={language:"en",…}` earlier on the line) → the English `.vtt` is still found (Task 2 test).
- `Origin:"https://ultracloud.cc/"` with trailing slash or path → sent as `https://ultracloud.cc` (Task 2 test); server with no `Origin` → no `Origin` header anywhere downstream (Task 1 tests).
- A show without a `dub` track in dub mode → clear `RuntimeError`, orchestrator falls through to AniZone (Task 3 test).
- Cloudflare "Just a moment" page → `RuntimeError` mentioning Cloudflare instead of "no results" (Task 3 test).
- Escaped URLs inside JS strings (`https://…`) and decimal episodes (`number:12.5`) → decoded URL, `"12.5"` kept (Task 2 tests).

---

### Task 1: Explicit `Origin` header through probe, proxy, CLI output and shell

**Files:**
- Modify: `extractors/streaming.py` (`_probe_headers`, `probe_hls_throughput`, `_download_segment`, `_read_playlist`)
- Modify: `extractors/hls_proxy.py` (`HlsPrefetchProxy.__init__`, `_fetch`, `run_proxy`)
- Modify: `extractors/__init__.py` (`_SpeedSelection.accept`)
- Modify: `extractor.py` (`hls_proxy_command`, `print_episode_result`)
- Modify: `animux` (`reset_stream_state`, `python_extractor_stream`, `animux_prepare_play_url`, mpv and IINA launch lines in `play_episode`)
- Test: `tests/test_hls_proxy.py`, `tests/test_stream_speed_selection.py`, `tests/test_shell_streaming_and_bridge.py`, `tests/test_orchestration.py`

**Interfaces:**
- Produces: `probe_hls_throughput(url, referer="", *, origin="", segments=3, max_bytes=524_288, timeout=6.0, clock=time.monotonic) -> HlsThroughput`
- Produces: `HlsPrefetchProxy(url, referer="", *, origin="", workers=6, ahead=8, idle_timeout=900.0, timeout=30.0, retries=3)`; `run_proxy(url, referer="", origin="", idle_timeout=900.0, workers=6, ahead=8, out=None)`
- Produces: CLI `anime-extractor hls-proxy [--referer URL] [--origin ORIGIN] [--idle-timeout S] [--workers N] [--ahead N] <url>`
- Produces: episode results may carry `"origin": str`; `extractor.py episode` prints `origin >https://host` when non-empty; shell variable `provider_origin`.

- [ ] **Step 1: Write failing tests**

In `tests/test_hls_proxy.py`, record `self.headers.get("Origin")` per request in `Upstream` (new list `Upstream.origins`, reset in `setUp`) and add:

```python
def test_origin_is_sent_only_when_given(self):
    self.get(self.segment_urls()[0])          # proxy built in setUp without origin
    self.assertTrue(all(o is None for o in Upstream.origins))

def test_explicit_origin_reaches_every_upstream_request(self):
    self.proxy.stop()
    self.proxy = HlsPrefetchProxy(self.master_url, referer="https://site.example/",
                                  origin="https://site.example", workers=2, ahead=2)
    self.proxy.start()
    self.get(self.segment_urls()[0])
    self.assertTrue(Upstream.origins)
    self.assertTrue(all(o == "https://site.example" for o in Upstream.origins))
```

In `HlsProxyCommandTests.setUp` pass `"--origin", "https://site.example"` and assert in its test that every recorded origin equals it.

In `tests/test_stream_speed_selection.py`: make `RateLimitedUpstream` record `Origin` (class list `origins`) and add `test_probe_sends_origin_only_when_given` (call once with `origin="https://o.example"` → all recorded equal it; once without → all `None`). In `SpeedAwareSourceSelectionTests.run_selection`, have `fake_probe` record `kwargs.get("origin")`; add `test_result_origin_is_passed_to_the_probe` where the source's result includes `"origin": "https://o.example"` and the recorded origin equals it.

In `tests/test_shell_streaming_and_bridge.py` (`HlsPrefetchShellTests`): add `provider_origin=''` to the harness defaults and a test where `extra="provider_origin=https://o.example"` makes the fake proxy args equal `["hls-proxy", "--referer", "https://site.example/", "--origin", "https://o.example", "<url>"]`; the existing test keeps asserting no `--origin` when empty. Add `test_direct_mpv_and_iina_receive_origin_header` asserting the source contains `--http-header-fields=Origin:$provider_origin` and `--mpv-http-header-fields=Origin:$provider_origin` inside `${provider_origin:+...}` expansions.

In `tests/test_orchestration.py` add `test_episode_output_prints_origin_line`: call `extractor.print_episode_result({"url": "https://x/m.m3u8", "extractor": "miruro", "referer": "https://r/", "origin": "https://r"})` with stdout captured; assert `"origin >https://r"` is a line.

- [ ] **Step 2: Run them to verify they fail**

Run: `python3 -m unittest tests.test_hls_proxy tests.test_stream_speed_selection tests.test_shell_streaming_and_bridge tests.test_orchestration 2>&1 | grep -E "^(FAIL|ERROR|Ran|OK|FAILED)"`
Expected: FAIL/ERROR in each new test (unexpected keyword `origin`, missing `--origin`, missing `origin >` line); the proxy test without origin fails because the proxy currently derives `Origin` from the referer.

- [ ] **Step 3: Implement**

- `streaming.py`: `_probe_headers(referer, origin="")` adds `Origin` only when `origin`; thread `origin` through `_read_playlist` and `_download_segment`; `probe_stream` unchanged (no origin).
- `hls_proxy.py`: store `self.origin`; `_fetch` sends `Origin` only when set; **delete** the referer-derived `Origin` block.
- `extractors/__init__.py`: `_SpeedSelection.accept` calls `self._probe(url, referer, origin=result.get("origin", ""))`.
- `extractor.py`: `--origin` in `hls_proxy_command` converters; `print_episode_result` prints `origin >` right after the `referer >` line when present.
- `animux`: `provider_origin=""` in `reset_stream_state` and next to the other `provider_*` resets in `python_extractor_stream`; parse it with `sed -n 's/^origin >//p' | head -n1` like `provider_referrer`; in `animux_prepare_play_url` add `${provider_origin:+--origin "$provider_origin"}` before `"$episode"`; mpv launch lines add `${provider_origin:+--http-header-fields=Origin:$provider_origin}`; IINA lines add `${provider_origin:+--mpv-http-header-fields=Origin:$provider_origin}`.

- [ ] **Step 4: Run tests to verify they pass, then the full suite**

Run: `python3 -m unittest discover -s tests 2>&1 | grep -E "^(FAIL:|ERROR:|Ran|OK|FAILED)"` and `sh -n animux`
Expected: only the pre-existing `test_anidb_uses_japanese_audio_for_sub_and_english_for_dub` failure; `sh -n` silent.

- [ ] **Step 5: Commit**

```bash
git add extractors/streaming.py extractors/hls_proxy.py extractors/__init__.py extractor.py animux tests/
git commit -m "feat(streaming): pass explicit Origin header through probe, proxy and players"
```

---

### Task 2: Miruro page parser

**Files:**
- Create: `extractors/miruro_parse.py`
- Create: `tests/fixtures/miruro/search_frieren.html`, `tests/fixtures/miruro/watch_frieren_ep1.html`
- Test: `tests/test_miruro_parse.py`

**Interfaces:**
- Produces (all pure functions, no network):
  - `normalize_origin(value: str) -> str` → `"scheme://host"` or `""`
  - `parse_search_items(page: str) -> list[dict]`; each item: `{"id": "miruro:<id>", "title": str, "total_episodes": int, "sub_episodes": int, "dub_episodes": int, "anilist_id": str, "mal_id": str, "extractor": "miruro"}`; `title` = `title.english`, else `title.romaji`
  - `parse_episode_numbers(page: str) -> list[str]`, unique, sorted numerically, decimals kept as written
  - `@dataclass(frozen=True) class MiruroServer: name: str; referer: str; origin: str; hls_url: str; subtitle_url: str`
  - `parse_tracks(page: str) -> dict[str, list[MiruroServer]]`, keys are track names (`"sub"`, `"ssub"`, `"dub"`), servers in page order, only servers with at least one `format:"hls"` stream (first one is `hls_url`)
  - `is_cloudflare_challenge(page: str) -> bool` (`<title>Just a moment` case-insensitive)

- [ ] **Step 1: Create the fixtures**

Synthetic, modeled on the real payload shape (no real stream hosts; use `*.example` hosts and a short id). `search_frieren.html`: one `<script>` line containing `…items:[{id:"wHWR9",external_ids:{mal:["52991"],anilist:["154587"]},title:{romaji:"Sousou no Frieren",english:"Frieren: Beyond Journey’s End",native:"葬送のフリーレン"},format:"TV",episode_count:28,episode_counts:{raw:28,sub:28,dub:28}},{id:"Xk2",external_ids:{mal:["1"],anilist:["2"]},title:{romaji:"Frieren Mini",english:null},format:"ONA",episode_count:10,episode_counts:{raw:10,sub:10,dub:0}}],entityItems:[]…`.

`watch_frieren_ep1.html`: one line with, in order: a hoisted assignment `c[0]={language:"es",label:"Spanish",file:"https://subs.example/es.vtt",format:"vtt",default:false};c[1]={language:"en",label:"English",file:"https://subs.example/en.vtt",format:"vtt",default:true};`, an episode list containing `{number:1,…},{number:2,…},{number:12.5,…}` and `.number=3`, then `tracks:[` with:
  - `{track:"ssub",providers:[{provider:"sun",skipTimes:b,servers:[{server:"icarus-3-1",headers:{Origin:"https://ultracloud.example/",Referer:"https://ultracloud.example/"},embed:null,streams:[{url:"https://cdn1.example/m.m3u8",format:"hls",quality:null}]},{server:"Vidstream-1",headers:{Referer:"https://megaplay.example/"},embed:null,streams:[{url:"https://cdn2.example/m.m3u8",format:"hls"}]}],subtitles:c}]}`
  - `{track:"sub",providers:[{provider:"sun",servers:[{server:"HD-1",headers:{Referer:"https://hd.example/"},streams:[{url:"https://cdn3.example/m.m3u8",format:"hls"}]}],subtitles:[]}]}`
  - `{track:"dub",providers:[{provider:"sun",servers:[{server:"HD-2",headers:{Referer:"https://hd.example/"},streams:[{url:"https://cdn4.example/v.mp4",format:"mp4"},{url:"https://cdn4.example/m.m3u8",format:"hls"}]}],subtitles:[]}]}`
  followed by `],config:{}`.

- [ ] **Step 2: Write the failing tests** (`tests/test_miruro_parse.py`, fixtures read relative to the test file)

```python
def test_normalize_origin_keeps_scheme_and_host_only(self):
    self.assertEqual(normalize_origin("https://ultracloud.cc/"), "https://ultracloud.cc")
    self.assertEqual(normalize_origin("https://a.example/x/y?z=1"), "https://a.example")
    self.assertEqual(normalize_origin(""), "")

def test_search_items(self):
    items = parse_search_items(SEARCH)
    self.assertEqual(items[0], {"id": "miruro:wHWR9", "title": "Frieren: Beyond Journey’s End",
        "total_episodes": 28, "sub_episodes": 28, "dub_episodes": 28,
        "anilist_id": "154587", "mal_id": "52991", "extractor": "miruro"})
    self.assertEqual(items[1]["title"], "Frieren Mini")      # english null -> romaji
    self.assertEqual(items[1]["dub_episodes"], 0)

def test_episode_numbers_are_unique_sorted_and_keep_decimals(self):
    self.assertEqual(parse_episode_numbers(WATCH), ["1", "2", "3", "12.5"])

def test_tracks_servers_headers_and_hoisted_subtitles(self):
    tracks = parse_tracks(WATCH)
    self.assertEqual(sorted(tracks), ["dub", "ssub", "sub"])
    first, second = tracks["ssub"]
    self.assertEqual(first, MiruroServer("icarus-3-1", "https://ultracloud.example/",
        "https://ultracloud.example", "https://cdn1.example/m.m3u8", "https://subs.example/en.vtt"))
    self.assertEqual(second.origin, "")
    self.assertEqual(second.subtitle_url, "https://subs.example/en.vtt")
    self.assertEqual(tracks["sub"][0].subtitle_url, "")
    self.assertEqual(tracks["dub"][0].hls_url, "https://cdn4.example/m.m3u8")   # mp4 skipped

def test_cloudflare_challenge_detection(self):
    self.assertTrue(is_cloudflare_challenge("<html><title>Just a moment...</title>"))
    self.assertFalse(is_cloudflare_challenge(WATCH))

def test_garbage_pages_parse_to_empty(self):
    for parse in (parse_search_items, parse_episode_numbers):
        self.assertEqual(parse("<html>nothing</html>"), [])
    self.assertEqual(parse_tracks("<html>nothing</html>"), {})
```

- [ ] **Step 3: Run to verify failure**

Run: `python3 -m unittest tests.test_miruro_parse`
Expected: ERROR `ModuleNotFoundError: No module named 'extractors.miruro_parse'`.

- [ ] **Step 4: Implement `extractors/miruro_parse.py`**

The payload is JavaScript object literals, so parse it rather than regex-slicing:

```
_js_literal(text, start) -> (value, end)
  Recursive-descent reader from text[start]:
  - '{' : object; keys are bare identifiers or "strings"; ':' ; value; ',' separated; '}'
  - '[' : array
  - '"' : JSON-style string (json.loads on the raw quoted slice handles \uXXXX, \", \\)
  - number literal: return the raw text (keeps "12.5", "1")
  - true/false/null/undefined/void 0 → True/False/None/None/None
  - any other bare identifier (b, c, …) → {"$ref": name}
  Skips whitespace. Raises ValueError on anything else.
```

- `_balanced_literal(page, marker)` finds `marker` (e.g. `items:[`, `tracks:[`) and reads the literal starting at its `[`.
- Hoisted refs: for `subtitles: {"$ref": name}`, collect entries matching `(?<![\w$])<name>\[(\d+)\]=` in the page text **before** the `tracks:[` marker and read each with `_js_literal`, ordered by index.
- Subtitle choice: among entries with `language` in `{"en","eng","english"}` or label starting `English`, the one with `default: true`, else the first; `""` if none. Use the subtitles of the server's provider for every server of that provider.
- `parse_episode_numbers`: regex `[,{;]number:(\d+(?:\.\d+)?)|\.number=(\d+(?:\.\d+)?)` (ani-cli's), unique, sort by `float`.

- [ ] **Step 5: Run to verify pass**

Run: `python3 -m unittest tests.test_miruro_parse -v`
Expected: 6 tests OK.

- [ ] **Step 6: Commit**

```bash
git add extractors/miruro_parse.py tests/test_miruro_parse.py tests/fixtures/miruro/
git commit -m "feat(miruro): parse search, episode and track payloads"
```

---

### Task 3: `MiruroExtractor` and English routing

**Files:**
- Create: `extractors/miruro.py`
- Modify: `extractors/base.py` (`SUPPORTED_SOURCES` gains `"miruro"`)
- Modify: `extractors/__init__.py` (import; `EXTRACTOR_CLASSES`; `SOURCE_ORDER` en = `("miruro", "anizone", "gogoanime")` for both dub values; `SOURCE_LABELS["miruro"] = "Miruro"`; `__all__`)
- Test: `tests/test_miruro_extractor.py`; update `tests/test_orchestration.py::test_english_skips_retired_anidb_and_prefers_anizone_then_gogoanime` and `tests/test_anidb_extractor.py::test_english_skips_retired_anidb_then_anizone_then_gogo` to expect Miruro first

**Interfaces:**
- Consumes: Task 2's parser functions and `MiruroServer`; `BaseAnimeExtractor._request_text(url, data=None, headers=None, referer=None)`; `ServerCandidate` from `extractors.base`.
- Produces: `MiruroExtractor(BaseAnimeExtractor)` with `site_name = "miruro"`, `supports_dub = True`, `base_url = "https://miruro.cx"`, `_VALID_URL = r"https?://(?:www\.)?miruro\.cx/watch/(?P<anime_id>[^/?#]+)(?:/[^?#]*)?\?(?:.*&)?ep=(?P<ep_no>[0-9.]+)"`, and:
  - `search(title, dub=False) -> list[dict]` (Task 2 items; in dub mode drop items with `dub_episodes == 0`)
  - `list_episodes(title_or_id, dub=False) -> list[str]` (fetches `ep=1` page)
  - `get_episode(title_or_id, episode, dub=False) -> dict`
  - `list_episode_servers(title_or_id, episode, dub=False) -> list[ServerCandidate]`
  - `resolve_episode_server(title_or_id, episode, server_id, dub=False) -> dict`
  - `extract(url, match=None) -> dict`
- Result dict keys: `url, referer, origin, extractor="miruro", format_id="miruro-hls", ext="m3u8", protocol="m3u8_native", episode_url, series_url, server_id=<server name>, candidate_id="miruro:<server name>", server_label=<server name>, source="miruro", audio_lang ("ja"|"en"), subtitle_url, subtitle_lang ("en" when subtitle_url else "")`.

- [ ] **Step 1: Write failing tests** (`tests/test_miruro_extractor.py`; patch `_request_text` with a function that serves the Task 2 fixtures by URL and records `(url, headers)`; patch the playlist check `_playlist_ok(server) -> bool` per test)

- `test_search_requests_search_route_and_returns_items`: URL is `https://miruro.cx/search?q=frieren` (query url-encoded); first id `miruro:wHWR9`.
- `test_dub_search_drops_shows_without_dub`.
- `test_list_episodes_reads_watch_page_for_episode_one`: requested URL `https://miruro.cx/watch/wHWR9/x?ep=1`; result `["1","2","3","12.5"]`.
- `test_sub_prefers_softsub_and_returns_origin_and_english_vtt`: `get_episode("miruro:wHWR9","1")` → `url == "https://cdn1.example/m.m3u8"`, `origin == "https://ultracloud.example"`, `referer == "https://ultracloud.example/"`, `subtitle_url == "https://subs.example/en.vtt"`, `subtitle_lang == "en"`, `audio_lang == "ja"`, `candidate_id == "miruro:icarus-3-1"`.
- `test_unreachable_servers_are_skipped`: `_playlist_ok` false for `icarus-3-1` → result is `Vidstream-1` with `origin == ""`.
- `test_falls_back_to_hardsub_track_when_softsub_servers_fail`: `_playlist_ok` false for every `ssub` server → `server_id == "HD-1"`, `subtitle_url == ""`.
- `test_dub_uses_dub_track_and_english_audio`: `audio_lang == "en"`, `url == "https://cdn4.example/m.m3u8"`.
- `test_missing_dub_track_raises_clear_error`: fixture variant without the dub track → `RuntimeError` whose message contains `"doblaje"`.
- `test_cloudflare_page_raises_clear_error`: `_request_text` returns `"<title>Just a moment...</title>"` → `RuntimeError` containing `"Cloudflare"`.
- `test_list_and_resolve_servers`: `list_episode_servers` gives candidates `["miruro:icarus-3-1","miruro:Vidstream-1"]` with `status == "available"`; `resolve_episode_server(..., "Vidstream-1")` and `(..., "miruro:Vidstream-1")` both return that server; unknown id → `ValueError`.
- In `tests/test_orchestration.py`: `test_english_order_is_miruro_anizone_gogoanime` asserting `SOURCE_ORDER[("en", False)] == SOURCE_ORDER[("en", True)] == ("miruro", "anizone", "gogoanime")`, and update the two existing English-order tests to expect a `miruro-search` call first (add a `fake_source("miruro", …)`).

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m unittest tests.test_miruro_extractor tests.test_orchestration tests.test_anidb_extractor 2>&1 | grep -E "^(FAIL|ERROR|Ran|OK|FAILED)"`
Expected: ERROR importing `extractors.miruro`; order tests FAIL.

- [ ] **Step 3: Implement `extractors/miruro.py` and register it**

- Page fetch: `_request_text(url, headers={"Accept": "text/html"})`; empty or `is_cloudflare_challenge` → `RuntimeError("Miruro bloqueó la petición (Cloudflare).")`.
- `_playlist_ok(server)`: GET `server.hls_url` with `Referer` and, only if set, `Origin`, timeout 4 s, via `urllib` (no subprocess); true when the body starts with `#EXTM3U`. Try at most 6 servers per track, in page order.
- Track order by mode from Global Constraints; no track for the mode → `RuntimeError("Miruro no ofrece doblaje inglés para este episodio.")` / `"…subtítulos en inglés…"`; all servers fail → `RuntimeError("Miruro: ningún servidor respondió.")`.
- `episode_url` = the watch URL for that episode; `series_url` = `https://miruro.cx/watch/<id>/x?ep=1`.

- [ ] **Step 4: Run to verify pass, then full suite**

Run: `python3 -m unittest discover -s tests 2>&1 | grep -E "^(FAIL:|ERROR:|Ran|OK|FAILED)"`
Expected: only the pre-existing failure.

- [ ] **Step 5: Commit**

```bash
git add extractors/miruro.py extractors/base.py extractors/__init__.py tests/
git commit -m "feat(miruro): add Miruro as the first English source"
```

---

### Task 4: Shell routing, docs and live verification

**Files:**
- Modify: `animux` — every `case` list that names AniZone as a source or id prefix also names Miruro: `cache_provider_for_id` (`miruro:*) printf '%s' miruro ;;`), `is_python_extractor_id` (`miruro:*` and `*miruro.cx/watch/*`), `route_provider_for_id` (`miruro:* | *miruro.cx/watch/*` → `provider="python-extractor"; sub_lang="en"`), `list_current_episode_servers` (both lists), `get_episode_url`, `episodes_list_uncached`, and the source validation lists near the `--source` option handling (currently lines ~5160 and ~5201); `provider_label` en text and the doctor `"English API"` line become `Miruro → AniZone → Gogoanime`
- Modify: `README.md` (English routing section and its `text` block), `animux.1`, `CHANGELOG.md` (Unreleased → Added: Miruro source; Changed: Origin header handling)
- Test: `tests/test_miruro_shell_routing.py`

**Interfaces:**
- Consumes: `miruro:` ids and `origin >` output from Tasks 1 and 3.

- [ ] **Step 1: Write failing tests** (use the `ShellHarness` helper from `tests/test_shell_streaming_and_bridge.py`)

```python
def test_cache_provider_for_miruro_ids(self):
    out = self.run_shell(self.functions("cache_provider_for_id") + "cache_provider_for_id miruro:abc")
    self.assertEqual(out, "miruro")

def test_miruro_ids_route_to_english_python_extractor(self):
    out = self.run_shell(self.functions("route_provider_for_id") +
        'provider=auto; sub_lang=es; route_provider_for_id miruro:abc; printf "%s %s" "$provider" "$sub_lang"')
    self.assertEqual(out, "python-extractor en")

def test_every_anizone_case_pattern_also_names_miruro(self):
    lines = [l for l in self.source.splitlines()
             if re.search(r"(anizone:\*|\|\s*anizone\b|\banizone\s*\))", l)]
    self.assertTrue(lines)
    for line in lines:
        self.assertIn("miruro", line, line)

def test_english_label_lists_miruro_first(self):
    self.assertIn("Miruro → AniZone → Gogoanime", self.source)
    self.assertNotIn('"AniZone → Gogoanime"', self.source)
```

- [ ] **Step 2: Run to verify failure**

Run: `python3 -m unittest tests.test_miruro_shell_routing`
Expected: 4 failures.

- [ ] **Step 3: Implement the shell and doc changes listed under Files**

- [ ] **Step 4: Run the full suite and syntax check**

Run: `python3 -m unittest discover -s tests 2>&1 | grep -E "^(FAIL:|ERROR:|Ran|OK|FAILED)"; sh -n animux && echo SH_OK`
Expected: only the pre-existing failure; `SH_OK`.

- [ ] **Step 5: Live verification (network)**

Run each and check the listed lines:
- `./anime-extractor search --lang en "frieren"` → first line starts `miruro:` and contains `Frieren`.
- `./anime-extractor episode --lang en "<that id>" 1 "Frieren"` → `extractor >miruro` (stderr), a `best >https://…m3u8` line, `subtitle_url >…vtt`, and `origin >` present iff the chosen server had one.
- `./anime-extractor episode --lang en --dub "<that id>" 1 "Frieren"` → `extractor >miruro`, `audio_lang >en`.
- `ANIMUX_PLAYER=debug ./animux --doctor | grep "English API"` → `Miruro → AniZone → Gogoanime`.
Expected: all four hold. If Miruro is unreachable at the time, record the observed error in the commit message body instead of claiming success.

- [ ] **Step 6: Commit**

```bash
git add animux README.md animux.1 CHANGELOG.md tests/test_miruro_shell_routing.py
git commit -m "feat(miruro): route Miruro ids in the shell and document English order"
```
