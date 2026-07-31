import io
import threading
import unittest

from extractors.streaming import (
    ProbeResult,
    choose_stable_quality,
    choose_stable_stream,
    probe_stream,
)
from extractors.base import infer_stream_metadata
from extractors.base import BaseAnimeExtractor, ServerCandidate


class FakeResponse:
    status = 206

    def __init__(self, payload):
        self.payload = io.BytesIO(payload)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, amount):
        return self.payload.read(amount)


class StreamingProbeTests(unittest.TestCase):
    def test_format_inference_uses_path_not_query_and_prefers_metadata(self):
        self.assertEqual(
            infer_stream_metadata("https://media.invalid/video.mp4?x=.m3u8"),
            ("mp4", "https"),
        )
        self.assertEqual(
            infer_stream_metadata("https://media.invalid/master.m3u8"),
            ("m3u8", "m3u8_native"),
        )

        extractor = BaseAnimeExtractor()
        extractor.site_name = "fixture"
        extractor._process_single_iframe = lambda *args: (
            "https://media.invalid/session",
            "https://embed.invalid/player",
            {"ext": "m3u8", "protocol": "m3u8_native"},
        )
        resolved = extractor._resolve_server_candidate(
            ServerCandidate(
                candidate_id="fixture:voe",
                source="fixture",
                server_id="voe",
                server_label="Voe",
                iframe_url="https://embed.invalid/player",
            ),
            {"episode_url": "https://fixture.invalid/episode/1"},
        )
        self.assertEqual(
            (resolved.ext, resolved.protocol),
            ("m3u8", "m3u8_native"),
        )
        self.assertEqual(
            infer_stream_metadata("https://media.invalid/hls/session"),
            ("", "https"),
        )
        self.assertEqual(
            infer_stream_metadata("https://player.invalid/embed/123"),
            ("", "https"),
        )
        self.assertEqual(
            infer_stream_metadata(
                "https://media.invalid/watch?file=video.mp4",
            ),
            ("", "https"),
        )
        self.assertEqual(
            infer_stream_metadata(
                "https://media.invalid/session",
                {"ext": "m3u8", "protocol": "m3u8_native"},
            ),
            ("m3u8", "m3u8_native"),
        )

    def test_probe_enforces_byte_limit_and_range_header(self):
        requests = []

        def opener(request, timeout):
            requests.append((request, timeout))
            return FakeResponse(b"x" * 100_000)

        ticks = iter((0.0, 0.1, 0.2))
        result = probe_stream(
            "animeflv:voe",
            "https://media.invalid/master.m3u8?token=secret",
            max_bytes=32_768,
            opener=opener,
            clock=lambda: next(ticks),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.bytes_read, 32_768)
        self.assertEqual(
            requests[0][0].headers["Range"], "bytes=0-32767"
        )

    def test_stable_selection_uses_score_not_completion_or_input_order(self):
        def probe(candidate_id, url, referer, **kwargs):
            if candidate_id.endswith("slow"):
                return ProbeResult(
                    candidate_id,
                    True,
                    latency=0.8,
                    bytes_read=100,
                    bytes_per_second=100_000,
                    status="ok",
                )
            return ProbeResult(
                candidate_id,
                True,
                latency=0.1,
                bytes_read=100,
                bytes_per_second=900_000,
                status="ok",
            )

        winner, measurements = choose_stable_stream(
            [
                {
                    "candidate_id": "animeflv:slow",
                    "url": "https://media.invalid/one",
                },
                {
                    "candidate_id": "animeflv:stable",
                    "url": "https://media.invalid/two",
                },
            ],
            probe=probe,
        )
        self.assertEqual(winner["candidate_id"], "animeflv:stable")
        self.assertEqual(len(measurements), 2)

    def test_timeout_cancels_cooperative_tasks_and_leaves_no_threads(self):
        operations_after_cancel = []

        def probe(candidate_id, url, referer, cancel_event, **kwargs):
            cancel_event.wait(1)
            if cancel_event.is_set():
                return ProbeResult(
                    candidate_id, False, status="cancelled"
                )
            operations_after_cancel.append(candidate_id)
            return ProbeResult(candidate_id, False)

        before = {
            thread.ident
            for thread in threading.enumerate()
            if thread.name.startswith("animux-probe")
        }
        choose_stable_stream(
            [
                {"candidate_id": "one", "url": "https://one.invalid"},
                {"candidate_id": "two", "url": "https://two.invalid"},
            ],
            global_timeout=0.01,
            probe=probe,
        )
        after = {
            thread.ident
            for thread in threading.enumerate()
            if thread.name.startswith("animux-probe")
        }
        self.assertEqual(operations_after_cancel, [])
        self.assertEqual(after, before)

    def test_stable_quality_uses_margin_and_prefers_720_when_doubtful(self):
        self.assertEqual(
            choose_stable_quality(
                900_000, ("1080p", "720p", "480p", "360p")
            ),
            "720p",
        )
        self.assertEqual(
            choose_stable_quality(
                1_300_000, ("1080p", "720p", "480p")
            ),
            "1080p",
        )
        self.assertIsNone(
            choose_stable_quality(None, ("1080p", "720p"))
        )


if __name__ == "__main__":
    unittest.main()
