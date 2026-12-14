import http.server
import os
import threading
import time
import unittest
from unittest import mock

from extractor import AnimeExtractor
from extractors.streaming import (
    HlsThroughput,
    PROGRESSIVE_ASSUMED_SECONDS,
    probe_hls_throughput,
    probe_progressive_throughput,
    probe_stream,
)


SEGMENT_SIZE = 200_000  # one-second segments -> 200 KB/s real bitrate


class RateLimitedUpstream(http.server.BaseHTTPRequestHandler):
    chunk_delay = 0.0
    chunk_size = 8192
    origins = []
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        RateLimitedUpstream.origins.append(self.headers.get("Origin"))
        path = self.path.split("?", 1)[0]
        if path == "/master.m3u8":
            body = (
                "#EXTM3U\n"
                "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\nlow/index.m3u8\n"
                "#EXT-X-STREAM-INF:BANDWIDTH=3400000,RESOLUTION=1920x1080\nhigh/index.m3u8\n"
            ).encode()
            return self._send(200, body)
        if path.endswith("index.m3u8"):
            if "low" in path:
                self.server.low_requested = True
            lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:1"]
            for index in range(8):
                lines += ["#EXTINF:1.0,", f"seg{index}.ts"]
            lines.append("#EXT-X-ENDLIST")
            return self._send(200, ("\n".join(lines) + "\n").encode())
        if path.endswith(".mp4") or path.endswith(".bin"):
            size = 1_440_000  # 1000 B/s over an assumed 24-minute episode
            if path.endswith(".bin"):
                self.send_response(200)  # no Content-Length, no Content-Range
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b"x" * 65_536)
                return None
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-{size - 1}/{size}")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            try:
                self.wfile.write(b"x" * size)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return None
        if path.endswith(".ts"):
            first, last = 0, SEGMENT_SIZE - 1
            header = self.headers.get("Range", "")
            if header.startswith("bytes="):
                start, _, end = header[6:].partition("-")
                first = int(start)
                last = min(int(end or last), SEGMENT_SIZE - 1)
            length = last - first + 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{SEGMENT_SIZE}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            sent = 0
            try:
                while sent < length:
                    size = min(self.chunk_size, length - sent)
                    self.wfile.write(b"x" * size)
                    self.wfile.flush()
                    sent += size
                    if self.chunk_delay:
                        time.sleep(self.chunk_delay)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return None
        return self._send(404, b"")

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HlsThroughputProbeTests(unittest.TestCase):
    def setUp(self):
        RateLimitedUpstream.chunk_delay = 0.0
        RateLimitedUpstream.origins = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RateLimitedUpstream)
        self.server.daemon_threads = True
        self.server.low_requested = False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/master.m3u8"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_fast_cdn_is_sustainable_for_the_highest_variant(self):
        result = probe_hls_throughput(self.url, max_bytes=65_536, timeout=2.0)
        self.assertTrue(result.ok)
        self.assertFalse(self.server.low_requested)
        self.assertAlmostEqual(result.required_bytes_per_second, SEGMENT_SIZE, delta=1)
        self.assertGreater(result.ratio, 1.2)

    def test_throttled_cdn_reports_ratio_below_real_bitrate(self):
        # ~40 KB/s per connection, three in parallel: ~120 KB/s < 200 KB/s.
        RateLimitedUpstream.chunk_delay = 0.2
        started = time.monotonic()
        result = probe_hls_throughput(self.url, max_bytes=65_536, timeout=1.0)
        self.assertLess(time.monotonic() - started, 3.0)
        self.assertTrue(result.ok)
        self.assertLess(result.ratio, 1.0)
        self.assertGreater(result.ratio, 0.2)

    def test_probe_sends_origin_only_when_given(self):
        probe_hls_throughput(self.url, origin="https://o.example", max_bytes=8192, timeout=2.0)
        self.assertTrue(RateLimitedUpstream.origins)
        self.assertTrue(all(o == "https://o.example" for o in RateLimitedUpstream.origins))
        RateLimitedUpstream.origins = []
        probe_hls_throughput(self.url, max_bytes=8192, timeout=2.0)
        self.assertTrue(RateLimitedUpstream.origins)
        self.assertTrue(all(o is None for o in RateLimitedUpstream.origins))

    def test_unreachable_stream_is_not_ok(self):
        result = probe_hls_throughput("http://127.0.0.1:9/master.m3u8", timeout=0.5)
        self.assertFalse(result.ok)
        self.assertIsNone(result.ratio)

    def test_stalled_segments_count_as_zero_speed(self):
        # The playlist answers but no segment byte arrives in time: that CDN cannot
        # stream, so it must not pass as "unmeasured" (which is accepted as is).
        RateLimitedUpstream.chunk_delay = 5.0
        RateLimitedUpstream.chunk_size = 1
        try:
            result = probe_hls_throughput(self.url, max_bytes=65_536, timeout=0.6)
        finally:
            RateLimitedUpstream.chunk_size = 8192
        self.assertTrue(result.ok)
        self.assertEqual(result.ratio, 0.0)

    def test_progressive_probe_uses_file_size_over_episode_length(self):
        url = self.url.replace("master.m3u8", "video.mp4")
        result = probe_progressive_throughput(url, max_bytes=262_144, timeout=2.0)
        self.assertTrue(result.ok)
        self.assertAlmostEqual(
            result.required_bytes_per_second, 1_440_000 / PROGRESSIVE_ASSUMED_SECONDS
        )
        self.assertGreater(result.ratio, 1.2)

    def test_progressive_probe_without_size_is_not_ok(self):
        url = self.url.replace("master.m3u8", "video.bin")
        result = probe_progressive_throughput(url, timeout=1.0)
        self.assertFalse(result.ok)
        self.assertIsNone(result.ratio)

    def test_generic_probe_measures_media_segments_for_hls(self):
        RateLimitedUpstream.chunk_delay = 0.2
        result = probe_stream("c1", self.url, max_bytes=65_536, timeout=1.0)
        self.assertTrue(result.ok)
        # Throttled segments, not the tiny playlist, set the measured speed.
        self.assertLess(result.bytes_per_second, 200_000)


def make_source(name, url, calls, ext="m3u8", origin=""):
    class Source:
        site_name = name
        supports_dub = True
        _VALID_URL = r"$^"

        def search(self, title, dub=False):
            return [{"id": f"{name}:x", "title": title, "extractor": name}]

        def list_episodes(self, ident, dub=False):
            return ["1"]

        def get_episode(self, ident, episode, dub=False):
            calls.append(name)
            result = {"url": url, "extractor": name, "ext": ext}
            if origin:
                result["origin"] = origin
            return result

    return Source


class SpeedAwareSourceSelectionTests(unittest.TestCase):
    def run_selection(self, sources, ratios, env=None, origin=""):
        calls = []
        probed = []
        self.probe_origins = []
        classes = tuple(
            make_source(name, url, calls, ext, origin) for name, url, ext in sources
        )
        extractor = AnimeExtractor(classes)

        def fake_probe(url, referer="", **kwargs):
            probed.append(url)
            self.probe_origins.append(kwargs.get("origin"))
            ratio = ratios.get(url)
            if ratio is None:
                return HlsThroughput(False)
            return HlsThroughput(True, ratio * 100_000, 100_000)

        extractor.stream_probe = fake_probe
        with mock.patch.dict(os.environ, env or {}, clear=False):
            result = extractor.get_episode(
                "Show", "1", title="Show", lang="es"
            )
        return result, calls, probed

    def test_fast_first_source_is_used_without_trying_others(self):
        result, calls, _ = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {"https://a/m.m3u8": 3.0},
        )
        self.assertEqual(result["extractor"], "jkanime")
        self.assertEqual(calls, ["jkanime"])

    def test_slow_first_source_falls_back_to_a_faster_one(self):
        result, calls, _ = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {"https://a/m.m3u8": 0.5, "https://b/m.m3u8": 2.0},
        )
        self.assertEqual(result["extractor"], "animeflv")
        self.assertEqual(calls, ["jkanime", "animeflv"])

    def test_when_every_source_is_slow_the_fastest_one_wins(self):
        result, calls, _ = self.run_selection(
            [
                ("jkanime", "https://a/m.m3u8", "m3u8"),
                ("animeflv", "https://b/m.m3u8", "m3u8"),
                ("animefenix", "https://c/m.m3u8", "m3u8"),
                ("tioanime", "https://d/m.m3u8", "m3u8"),
            ],
            {
                "https://a/m.m3u8": 0.4,
                "https://b/m.m3u8": 0.9,
                "https://c/m.m3u8": 0.6,
                "https://d/m.m3u8": 5.0,
            },
        )
        # At most two extra sources are tried, bounding startup time.
        self.assertEqual(calls, ["jkanime", "animeflv", "animefenix"])
        self.assertEqual(result["extractor"], "animeflv")

    def test_web_player_never_replaces_a_slow_native_stream(self):
        result, calls, _ = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/embed", "html")],
            {"https://a/m.m3u8": 0.5},
        )
        self.assertEqual(result["extractor"], "jkanime")

    def test_direct_files_and_failed_probes_are_accepted_as_is(self):
        result, calls, probed = self.run_selection(
            [("jkanime", "https://a/video.mp4", "mp4"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {},
        )
        self.assertEqual(result["extractor"], "jkanime")
        # Direct files are measured too; one that cannot be measured is used as is.
        self.assertEqual(probed, ["https://a/video.mp4"])
        result, calls, probed = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {},
        )
        self.assertEqual(result["extractor"], "jkanime")
        self.assertEqual(calls, ["jkanime"])

    def test_result_origin_is_passed_to_the_probe(self):
        self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8")],
            {"https://a/m.m3u8": 3.0},
            origin="https://o.example",
        )
        self.assertEqual(self.probe_origins, ["https://o.example"])

    def test_measured_result_carries_cdn_fields(self):
        from extractors import _SpeedSelection

        probe = lambda url, referer="", **kw: HlsThroughput(True, 900_000, 300_000)
        selection = _SpeedSelection(probe)
        result = {"url": "https://a/m.m3u8", "referer": "", "ext": "m3u8"}
        extractor = mock.Mock(site_name="jkanime")
        self.assertTrue(selection.accept(extractor, result))
        self.assertEqual(selection.best()["cdn_bytes_per_second"], 900_000)
        self.assertEqual(selection.best()["cdn_ratio"], 3.0)

    def test_direct_file_is_measured_and_slow_one_falls_back(self):
        result, calls, probed = self.run_selection(
            [("jkanime", "https://a/video.mp4", "mp4"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {"https://a/video.mp4": 0.2, "https://b/m.m3u8": 3.0},
        )
        self.assertEqual(result["extractor"], "animeflv")
        self.assertEqual(probed, ["https://a/video.mp4", "https://b/m.m3u8"])

    def test_speed_check_can_be_disabled(self):
        result, calls, probed = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {"https://a/m.m3u8": 0.1},
            env={"ANIMUX_SPEED_CHECK": "0"},
        )
        self.assertEqual(result["extractor"], "jkanime")
        self.assertEqual(probed, [])


class Server:
    def __init__(self, candidate_id):
        self.candidate_id = candidate_id


def make_multi_source(name, servers, log, listing=True):
    """servers: candidate id -> (url, seconds to resolve, or an Event to wait on)."""

    class Source:
        site_name = name
        supports_dub = True
        _VALID_URL = r"$^"

        def search(self, title, dub=False):
            return [{"id": f"{name}:x", "title": title, "extractor": name}]

        def list_episodes(self, ident, dub=False):
            return ["1"]

        def get_episode(self, ident, episode, dub=False):
            log.append(("single", name))
            url, wait = next(iter(servers.values()))
            if isinstance(wait, Exception):
                raise wait  # every server broken: the old way fails as well
            return {"url": url, "extractor": name, "ext": "m3u8"}

        def list_episode_servers(self, ident, episode, dub=False):
            if not listing:
                raise NotImplementedError("no listing")
            return [Server(candidate_id) for candidate_id in servers]

        def resolve_episode_server(self, ident, episode, server_id, dub=False):
            url, wait = servers[server_id]
            if isinstance(wait, threading.Event):
                wait.wait(30)
            elif isinstance(wait, Exception):
                raise wait
            else:
                time.sleep(wait)
            log.append(("resolved", server_id))
            return {"url": url, "extractor": name, "ext": "m3u8", "candidate_id": server_id}

    return Source


class ParallelServerRaceTests(unittest.TestCase):
    """Servers of one source are resolved and measured at once; the best smooth one wins."""

    def run_race(self, sources, speeds, race_seconds=None, **constants):
        """sources: [(name, servers, listing)]; speeds: url -> (bytes/s, bytes/s needed)."""
        log = []
        extractor = AnimeExtractor(tuple(
            make_multi_source(name, servers, log, listing) for name, servers, listing in sources
        ))

        def fake_probe(url, referer="", **kwargs):
            log.append(("probe", url))
            if url not in speeds:
                return HlsThroughput(False)
            return HlsThroughput(True, *speeds[url])

        extractor.stream_probe = fake_probe
        import contextlib
        import extractors
        if race_seconds is not None:
            constants["SERVER_RACE_SECONDS"] = race_seconds
        with contextlib.ExitStack() as stack:
            for name, value in constants.items():
                stack.enter_context(mock.patch.object(extractors, name, value))
            return extractor.get_episode("Show", "1", title="Show", lang="es"), log

    def test_smooth_lower_quality_server_beats_stalling_higher_quality(self):
        # Measured 13-dic: tengu 720p at 78x, nika 1080p at 0.5x.
        result, _ = self.run_race(
            [("jkanime", {"nika": ("https://nika/m.m3u8", 0.0), "tengu": ("https://tengu/m.m3u8", 0.0)}, True)],
            {"https://nika/m.m3u8": (104_000, 225_000), "https://tengu/m.m3u8": (12_000_000, 156_000)},
        )
        self.assertEqual(result["url"], "https://tengu/m.m3u8")
        self.assertAlmostEqual(result["cdn_ratio"], 12_000_000 / 156_000)

    def test_highest_quality_wins_when_both_are_smooth(self):
        result, _ = self.run_race(
            [("jkanime", {"tengu": ("https://tengu/m.m3u8", 0.0), "nika": ("https://nika/m.m3u8", 0.0)}, True)],
            {"https://nika/m.m3u8": (500_000, 225_000), "https://tengu/m.m3u8": (12_000_000, 156_000)},
        )
        self.assertEqual(result["url"], "https://nika/m.m3u8")

    def test_equal_quality_goes_to_the_faster_server(self):
        result, _ = self.run_race(
            [("jkanime", {"a": ("https://a/m.m3u8", 0.0), "b": ("https://b/m.m3u8", 0.0)}, True)],
            {"https://a/m.m3u8": (400_000, 200_000), "https://b/m.m3u8": (900_000, 200_000)},
        )
        self.assertEqual(result["url"], "https://b/m.m3u8")

    def test_servers_are_measured_at_the_same_time(self):
        servers = {name: (f"https://{name}/m.m3u8", 0.4) for name in ("a", "b", "c")}
        started = time.monotonic()
        result, _ = self.run_race(
            [("jkanime", servers, True)],
            {f"https://{name}/m.m3u8": (900_000, 200_000) for name in servers},
        )
        self.assertLess(time.monotonic() - started, 1.0)  # one after another would be 1.2 s
        self.assertEqual(result["extractor"], "jkanime")

    def test_hung_server_does_not_hold_the_episode(self):
        release = threading.Event()
        self.addCleanup(release.set)
        started = time.monotonic()
        # "ok" is slow, so no smooth server cuts the wait short: only the deadlines do.
        result, _ = self.run_race(
            [("jkanime", {"hung": ("https://hung/m.m3u8", release), "ok": ("https://ok/m.m3u8", 0.0)}, True)],
            {"https://ok/m.m3u8": (100_000, 200_000)},
            race_seconds=0.5, SERVER_PROBE_SECONDS=0.5,
        )
        self.assertLess(time.monotonic() - started, 1.6)
        self.assertEqual(result["url"], "https://ok/m.m3u8")

    def test_late_server_still_gets_its_full_measuring_time(self):
        # Seen 13-dic: tengu answered at the end of the race, got 0.5 s to measure and
        # came out at 0x, so a 0.2x server won.
        seen = {}
        log = []
        extractor = AnimeExtractor((make_multi_source(
            "jkanime", {"early": ("https://early/m.m3u8", 0.0), "late": ("https://late/m.m3u8", 0.4)}, log
        ),))

        def probe(url, referer="", **kwargs):
            seen[url] = kwargs.get("timeout")
            if "late" in url:
                return HlsThroughput(True, 900_000, 200_000)
            return HlsThroughput(True, 40_000, 200_000)

        extractor.stream_probe = probe
        import extractors
        with mock.patch.object(extractors, "SERVER_RACE_SECONDS", 0.5), \
                mock.patch.object(extractors, "SERVER_PROBE_SECONDS", 0.6):
            result = extractor.get_episode("Show", "1", title="Show", lang="es")
        self.assertEqual(seen["https://late/m.m3u8"], 0.6)
        self.assertEqual(result["url"], "https://late/m.m3u8")

    def test_search_stops_after_the_budget_when_a_slow_stream_is_in_hand(self):
        result, log = self.run_race(
            [
                ("jkanime", {"a": ("https://a/m.m3u8", 0.0), "b": ("https://b/m.m3u8", 0.0)}, True),
                ("animeflv", {"c": ("https://c/m.m3u8", 0.0), "d": ("https://d/m.m3u8", 0.0)}, True),
            ],
            {"https://a/m.m3u8": (100_000, 200_000), "https://c/m.m3u8": (900_000, 200_000)},
            EPISODE_SEARCH_SECONDS=0.0,
        )
        self.assertEqual(result["url"], "https://a/m.m3u8")
        self.assertNotIn(("resolved", "c"), log)

    def test_source_without_server_list_uses_single_answer(self):
        result, log = self.run_race(
            [("jkanime", {"a": ("https://a/m.m3u8", 0.0), "b": ("https://b/m.m3u8", 0.0)}, False)],
            {"https://a/m.m3u8": (900_000, 200_000)},
        )
        self.assertEqual(result["url"], "https://a/m.m3u8")
        self.assertIn(("single", "jkanime"), log)
        self.assertNotIn(("resolved", "a"), log)

    def test_source_whose_servers_all_fail_falls_through(self):
        broken = RuntimeError("sin stream")
        result, _ = self.run_race(
            [
                ("jkanime", {"a": ("https://a/m.m3u8", broken), "b": ("https://b/m.m3u8", broken)}, True),
                ("animeflv", {"c": ("https://c/m.m3u8", 0.0), "d": ("https://d/m.m3u8", 0.0)}, True),
            ],
            {"https://c/m.m3u8": (900_000, 200_000), "https://d/m.m3u8": (300_000, 200_000)},
        )
        self.assertEqual(result["url"], "https://c/m.m3u8")

    def test_every_server_slow_moves_to_the_next_source(self):
        result, _ = self.run_race(
            [
                ("jkanime", {"a": ("https://a/m.m3u8", 0.0), "b": ("https://b/m.m3u8", 0.0)}, True),
                ("animeflv", {"c": ("https://c/m.m3u8", 0.0), "d": ("https://d/m.m3u8", 0.0)}, True),
            ],
            {
                "https://a/m.m3u8": (100_000, 200_000), "https://b/m.m3u8": (140_000, 200_000),
                "https://c/m.m3u8": (600_000, 200_000), "https://d/m.m3u8": (100_000, 200_000),
            },
        )
        self.assertEqual(result["url"], "https://c/m.m3u8")


    def test_clearly_fast_server_does_not_wait_for_slow_ones(self):
        import extractors
        log = []
        extractor = AnimeExtractor((make_multi_source(
            "jkanime", {"fast": ("https://fast/m.m3u8", 0.0), "slow": ("https://slow/m.m3u8", 0.0)}, log
        ),))

        def probe(url, referer="", **kwargs):
            if "slow" in url:
                time.sleep(2.0)  # a stalling CDN uses its whole measuring time
                return HlsThroughput(True, 10_000, 200_000)
            return HlsThroughput(True, 900_000, 200_000)

        extractor.stream_probe = probe
        started = time.monotonic()
        with mock.patch.object(extractors, "SMOOTH_GRACE_SECONDS", 0.3):
            result = extractor.get_episode("Show", "1", title="Show", lang="es")
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(result["url"], "https://fast/m.m3u8")


class ServerContextReuseTests(unittest.TestCase):
    """Listing the servers and resolving each one read the episode page once."""

    def test_episode_page_is_read_once_for_listing_and_resolving(self):
        from extractors.base import BaseAnimeExtractor

        class Site(BaseAnimeExtractor):
            site_name = "jkanime"
            reads = 0

            def _episode_server_context(self, title_or_id, episode, dub=False):
                Site.reads += 1
                return {"episode_url": "https://jkanime.net/x/1/",
                        "iframe_urls": ["https://jkanime.net/jkplayer/a", "https://jkanime.net/jkplayer/b"]}

            def _process_single_iframe(self, iframe_url, referer, priority):
                return iframe_url + ".m3u8", iframe_url

        site = Site()
        candidates = site.list_episode_servers("jkanime:x", "1")
        for candidate in candidates:
            site.resolve_episode_server("jkanime:x", "1", server_id=candidate.candidate_id)
        self.assertEqual(Site.reads, 1)
        site.list_episode_servers("jkanime:x", "2")
        self.assertEqual(Site.reads, 2)  # another episode is another page

    def test_page_is_read_again_after_two_minutes(self):
        from extractors import base
        from extractors.base import BaseAnimeExtractor

        class Site(BaseAnimeExtractor):
            site_name = "jkanime"
            reads = 0

            def _episode_server_context(self, title_or_id, episode, dub=False):
                Site.reads += 1
                return {"episode_url": "https://jkanime.net/x/1/", "iframe_urls": []}

        site = Site()
        with mock.patch.object(base.time, "monotonic", side_effect=[0.0, 121.0]):
            site.list_episode_servers("jkanime:x", "1")
            site.list_episode_servers("jkanime:x", "1")
        self.assertEqual(Site.reads, 2)


def throttled_hls(seg_size, seg_seconds=1.0, chunk_size=16_384, chunk_delay=0.0, playlist_delay=0.0):
    """A local HLS server: 8 segments of seg_size bytes, each seg_seconds long."""

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path.endswith(".m3u8"):
                time.sleep(playlist_delay)
                lines = ["#EXTM3U", f"#EXT-X-TARGETDURATION:{int(seg_seconds)}"]
                for index in range(8):
                    lines += [f"#EXTINF:{seg_seconds},", f"seg{index}.ts"]
                body = ("\n".join(lines + ["#EXT-X-ENDLIST"]) + "\n").encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            first, last = 0, seg_size - 1
            header = self.headers.get("Range", "")
            if header.startswith("bytes="):
                start, _, end = header[6:].partition("-")
                first, last = int(start), min(int(end or last), seg_size - 1)
            length = last - first + 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{seg_size}")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            sent = 0
            try:
                while sent < length:
                    size = min(chunk_size, length - sent)
                    self.wfile.write(b"x" * size)
                    self.wfile.flush()
                    sent += size
                    if chunk_delay:
                        time.sleep(chunk_delay)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/index.m3u8"


class ReviewFindingTests(unittest.TestCase):
    """Final review of 2026-12-13: leftover probes, 1080p losing to 720p, empty race."""

    def serve(self, *args, **kwargs):
        server, url = throttled_hls(*args, **kwargs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return url

    def test_playlist_that_does_not_answer_in_time_counts_as_zero_speed(self):
        # Seen 13-dic on the phone: nika took up to 8.6 s to answer at all, the probe gave up
        # on the playlist, and the stream was accepted as "sin medir".
        url = self.serve(200_000, playlist_delay=1.5)
        result = probe_hls_throughput(url, timeout=0.5)
        self.assertTrue(result.ok)
        self.assertEqual(result.ratio, 0.0)

    def test_refused_playlist_is_still_unmeasured(self):
        result = probe_hls_throughput("http://127.0.0.1:9/index.m3u8", timeout=0.5)
        self.assertFalse(result.ok)

    def test_probe_stops_when_the_race_is_over(self):
        url = self.serve(2_000_000, chunk_size=4096, chunk_delay=0.2)  # ~20 KB/s per connection
        stop = threading.Event()
        threading.Timer(0.3, stop.set).start()
        started = time.monotonic()
        probe_hls_throughput(url, timeout=5.0, stop=stop)
        self.assertLess(time.monotonic() - started, 1.5)

    def test_abandoned_probe_does_not_hold_the_program_exit(self):
        # The CLI waits for the extractor process to exit; a probe left running must not delay it.
        url = self.serve(2_000_000, chunk_size=4096, chunk_delay=0.2)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = (
            "import sys, threading, time\n"
            f"sys.path.insert(0, {root!r})\n"
            "from extractors.streaming import probe_hls_throughput\n"
            f"threading.Thread(target=probe_hls_throughput, args=({url!r},), kwargs={{'timeout': 8.0}}, daemon=True).start()\n"
            "time.sleep(0.5)\n"
        )
        import subprocess
        import sys
        started = time.monotonic()
        subprocess.run([sys.executable, "-I", "-c", script], check=True, timeout=30)
        self.assertLess(time.monotonic() - started, 3.0)

    def test_smooth_1080p_still_beats_faster_720p_with_the_real_probe(self):
        import extractors
        # 720p: 150 KB/s needed, unthrottled. 1080p: 500 KB/s needed, ~1 MB/s over three
        # connections (2x): smooth, but reading 3 x 512 KB takes ~1.5 s.
        fast_720 = self.serve(150_000)
        smooth_1080 = self.serve(1_000_000, seg_seconds=2.0, chunk_size=16_384, chunk_delay=0.05)
        log = []
        extractor = AnimeExtractor((make_multi_source(
            "jkanime", {"tengu": (fast_720, 0.0), "nika": (smooth_1080, 0.0)}, log
        ),))
        with mock.patch.object(extractors, "SMOOTH_GRACE_SECONDS", 1.0):
            result = extractor.get_episode("Show", "1", title="Show", lang="es")
        self.assertEqual(result["url"], smooth_1080)
        self.assertGreater(result["cdn_ratio"], 1.2)

    def test_source_whose_links_all_come_late_still_plays_the_old_way(self):
        import extractors
        log = []
        extractor = AnimeExtractor((
            make_multi_source("jkanime", {"a": ("https://a/m.m3u8", 0.5), "b": ("https://b/m.m3u8", 0.5)}, log),
            make_multi_source("animeflv", {"c": ("https://c/m.m3u8", 0.0), "d": ("https://d/m.m3u8", 0.0)}, log),
        ))
        extractor.stream_probe = lambda url, referer="", **kw: HlsThroughput(True, 900_000, 200_000)
        with mock.patch.object(extractors, "SERVER_RACE_SECONDS", 0.2):
            result = extractor.get_episode("Show", "1", title="Show", lang="es")
        self.assertEqual(result["extractor"], "jkanime")
        self.assertIn(("single", "jkanime"), log)


if __name__ == "__main__":
    unittest.main()
