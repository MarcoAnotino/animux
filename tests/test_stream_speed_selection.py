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
        self.assertEqual(probed, [])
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

    def test_speed_check_can_be_disabled(self):
        result, calls, probed = self.run_selection(
            [("jkanime", "https://a/m.m3u8", "m3u8"), ("animeflv", "https://b/m.m3u8", "m3u8")],
            {"https://a/m.m3u8": 0.1},
            env={"ANIMUX_SPEED_CHECK": "0"},
        )
        self.assertEqual(result["extractor"], "jkanime")
        self.assertEqual(probed, [])


if __name__ == "__main__":
    unittest.main()
