# Smooth servers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Pick, per source, the highest-quality server that streams without stalling, measured in parallel.
**Architecture:** `extractors/streaming.py` gains a progressive probe and a "reached but nothing arrived" result; `extractors/__init__.py` races a source's servers in daemon threads and `_SpeedSelection` chooses. Android's HomeViewModel asks for the feed before the cover.
**Tech Stack:** Python 3 stdlib (unittest, threading), Kotlin/Compose tests.
**Spec:** docs/superpowers/specs/2026-12-13-smooth-servers-design.md

## Global Constraints
- `SUSTAINABLE_SPEED_RATIO = 1.2` and `SPEED_FALLBACK_SOURCES = 2` unchanged.
- New constants in `extractors/__init__.py`: `MAX_RACED_SERVERS = 4`, `SERVER_RACE_SECONDS = 8.0`, `SERVER_PROBE_SECONDS = 4.5`, `SMOOTH_GRACE_SECONDS = 1.5`, `EPISODE_SEARCH_SECONDS = 8.0` (tuned on real servers 13-dic; first written 7.0 / 3.0, no grace, no search cap).
- New in `extractors/streaming.py`: `PROGRESSIVE_ASSUMED_SECONDS = 1440`.
- `ANIMUX_SPEED_CHECK=0` keeps the old first-answer behaviour.
- No new dependencies or permissions; every request through `safe_urlopen`.

## Review Focus
1. A server whose resolution hangs past the race deadline: the episode still starts with the others; the CLI exits without waiting for it.
2. All servers of a source fail to resolve: falls through to the next source like today.
3. A source with one server or no server listing (`_episode_server_context` not implemented): old single-answer path.
4. Two smooth servers: the higher bitrate wins; two equal bitrates: the faster wins.
5. Progressive file with no Content-Length/Content-Range total: probe not ok, treated as unmeasured.

---

### Task 1: Probes
**Files:** Modify `extractors/streaming.py`; Test `tests/test_stream_speed_selection.py`
**Produces:** `probe_progressive_throughput(url, referer="", *, origin="", max_bytes=4_194_304, timeout=3.0, clock=time.monotonic) -> HlsThroughput` (required = total size / PROGRESSIVE_ASSUMED_SECONDS); `probe_stream_throughput(url, referer="", *, origin="", hls=True, timeout=...)` dispatcher; `probe_hls_throughput` returns `HlsThroughput(True, 0.0, required>0)` when the playlist was read but no segment byte arrived.
- [ ] RED: `test_stalled_segments_count_as_zero_speed`, `test_progressive_probe_uses_file_size_over_episode_length`, `test_progressive_probe_without_size_is_not_ok`.
- [ ] GREEN, suite, commit.

### Task 2: Parallel server race
**Files:** Modify `extractors/__init__.py`; Test `tests/test_stream_speed_selection.py`
**Produces:** `AnimeExtractor._measured_episode(extractor, request_id, episode, dub, speed) -> bool` (True = speed has a final pick); `_SpeedSelection.consider(extractor, measured) -> bool` where `measured` is a list of `(result, HlsThroughput|None)`; `_SpeedSelection.measure(result, timeout)`.
- [ ] RED: `test_smooth_lower_quality_server_beats_stalling_higher_quality`, `test_highest_quality_wins_when_both_are_smooth`, `test_servers_are_measured_at_the_same_time`, `test_hung_server_does_not_hold_the_episode`, `test_source_without_server_list_uses_single_answer`, `test_direct_file_is_measured_and_slow_one_falls_back`; update `test_direct_files_and_failed_probes_are_accepted_as_is` (mp4 now probed).
- [ ] GREEN, suite, commit.

### Task 3: Inicio feed before cover
**Files:** Modify `android/app/src/main/java/com/animux/app/ui/home/HomeViewModel.kt`, `android/app/src/test/java/com/animux/app/FakeBackend.kt`; Test `HomeViewModelTest`
- [ ] RED: `feedIsAskedBeforeTheCover`. GREEN, Kotlin suite, commit.

### Task 4: Docs + phone
- [ ] README/CHANGELOG/SECURITY_AUDIT note; release build; phone: episode start time and buffer ahead on Tempal ep 12; commit.
