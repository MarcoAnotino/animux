import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "android" / "app" / "src" / "main" / "python"))

import mobile_api  # noqa: E402


class FakeExtractor:
    def __init__(self, error=None):
        self.error = error

    def _maybe_fail(self):
        if self.error:
            raise self.error

    def search(self, title, dub=False, lang="es"):
        self._maybe_fail()
        return [{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro", "extra": 1}]

    def list_episodes(self, title_or_id, dub=False, lang="es"):
        self._maybe_fail()
        return ["1", "2"]

    def get_episode(self, title_or_id, episode, dub=False, title=None, lang="es"):
        self._maybe_fail()
        return {"url": "u", "extractor": "miruro"}


class MobileApiTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(mobile_api, "_extractor", FakeExtractor())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mobile_api.proxy_stop)

    def test_search_returns_items_json(self):
        self.assertEqual(
            json.loads(mobile_api.search("t", "en", False)),
            {"ok": True, "items": [{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro"}]},
        )

    def test_episodes_returns_numbers(self):
        self.assertEqual(json.loads(mobile_api.episodes("miruro:a", "en", False, "T")),
                         {"ok": True, "episodes": ["1", "2"]})

    def test_episode_fills_missing_keys(self):
        result = json.loads(mobile_api.episode("miruro:a", "1", "en", False, "T"))["result"]
        self.assertEqual(result["url"], "u")
        self.assertEqual(result["origin"], "")
        self.assertEqual(result["subtitle_url"], "")
        self.assertEqual(result["audio_lang"], "")

    def test_errors_become_ok_false(self):
        with mock.patch.object(mobile_api, "_extractor", FakeExtractor(RuntimeError("boom"))):
            for raw in (
                mobile_api.search("t", "en", False),
                mobile_api.episodes("miruro:a", "en", False, "T"),
                mobile_api.episode("miruro:a", "1", "en", False, "T"),
            ):
                self.assertEqual(json.loads(raw), {"ok": False, "error": "boom"})

    def test_proxy_start_passes_headers_and_restarts(self):
        events = []

        class FakeProxy:
            def __init__(self, url, referer="", **kwargs):
                self.url = url
                events.append(("init", url, referer, kwargs.get("origin")))

            def start(self):
                events.append(("start", self.url))
                return "http://127.0.0.1:9/p/0.m3u8"

            def stop(self):
                events.append(("stop", self.url))

        with mock.patch.object(mobile_api, "HlsPrefetchProxy", FakeProxy):
            first = json.loads(mobile_api.proxy_start("u1", "r", "https://o"))
            mobile_api.proxy_start("u2", "", "")
            mobile_api.proxy_stop()
        self.assertEqual(first, {"ok": True, "url": "http://127.0.0.1:9/p/0.m3u8"})
        self.assertEqual(events, [
            ("init", "u1", "r", "https://o"), ("start", "u1"),
            ("stop", "u1"), ("init", "u2", "", ""), ("start", "u2"),
            ("stop", "u2"),
        ])

    def test_proxy_start_failure_is_reported(self):
        class Broken:
            def __init__(self, *a, **k):
                raise OSError("no port")

        with mock.patch.object(mobile_api, "HlsPrefetchProxy", Broken):
            self.assertEqual(json.loads(mobile_api.proxy_start("u", "", "")),
                             {"ok": False, "error": "no port"})

    def test_proxy_stop_is_idempotent(self):
        self.assertEqual(json.loads(mobile_api.proxy_stop()), {"ok": True})
        self.assertEqual(json.loads(mobile_api.proxy_stop()), {"ok": True})


class SubtitleTests(unittest.TestCase):
    ASS = b"[Script Info]\n; English\nScriptType: v4.00+\n\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi\n"
    VTT = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n"
    SRT = b"1\n00:00:01,000 --> 00:00:02,000\nHi\n"

    def fetch(self, body, error=None):
        calls = []

        def fake(url, headers):
            calls.append((url, headers))
            if error:
                raise error
            return body

        return calls, mock.patch.object(mobile_api, "_fetch_bytes", fake)

    def run_subtitle(self, body, **kwargs):
        import tempfile
        tmp = tempfile.mkdtemp()
        calls, patcher = self.fetch(body, **kwargs)
        with patcher:
            reply = json.loads(mobile_api.subtitle("https://s/x.jpeg", "https://r/", "https://r", tmp))
        return calls, reply

    def test_ass_labelled_vtt_is_detected_by_content(self):
        calls, reply = self.run_subtitle(self.ASS)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["mime"], "text/x-ssa")
        self.assertTrue(reply["path"].endswith(".ass"))
        self.assertEqual(pathlib.Path(reply["path"]).read_bytes(), self.ASS)
        self.assertEqual(calls[0][1]["Referer"], "https://r/")
        self.assertEqual(calls[0][1]["Origin"], "https://r")

    def test_vtt_and_srt_are_detected(self):
        self.assertEqual(self.run_subtitle(self.VTT)[1]["mime"], "text/vtt")
        self.assertEqual(self.run_subtitle(b"\xef\xbb\xbf" + self.VTT)[1]["mime"], "text/vtt")
        self.assertEqual(self.run_subtitle(self.SRT)[1]["mime"], "application/x-subrip")

    def test_no_origin_header_when_empty(self):
        import tempfile
        calls, patcher = self.fetch(self.VTT)
        with patcher:
            mobile_api.subtitle("https://s/x.vtt", "", "", tempfile.mkdtemp())
        self.assertNotIn("Origin", calls[0][1])
        self.assertNotIn("Referer", calls[0][1])

    def test_unknown_content_and_download_errors_are_reported(self):
        self.assertFalse(self.run_subtitle(b"<html>403</html>")[1]["ok"])
        reply = self.run_subtitle(b"", error=OSError("HTTP 403"))[1]
        self.assertEqual(reply, {"ok": False, "error": "HTTP 403"})


if __name__ == "__main__":
    unittest.main()
