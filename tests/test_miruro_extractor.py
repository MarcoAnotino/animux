import pathlib
import re
import unittest
from unittest.mock import Mock

from extractors.miruro import MiruroExtractor

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "miruro"
SEARCH = (FIXTURES / "search_frieren.html").read_text(encoding="utf-8")
WATCH = (FIXTURES / "watch_frieren_ep1.html").read_text(encoding="utf-8")
WATCH_NO_DUB = re.sub(r',\{track:"dub".*?subtitles:\[\]\}\]\}', "", WATCH, flags=re.S)


class MiruroExtractorTests(unittest.TestCase):
    def setUp(self):
        self.extractor = MiruroExtractor()
        self.extractor._log = Mock()
        self.requests = []
        self.watch_page = WATCH
        self.failing = set()

        def request_text(url, data=None, headers=None, referer=None):
            self.requests.append((url, headers or {}))
            if "/search?" in url:
                return SEARCH
            if "/watch/" in url:
                return self.watch_page
            return ""

        self.extractor._request_text = request_text
        self.extractor._playlist_ok = lambda server: server.name not in self.failing

    def test_no_dub_fixture_really_lacks_dub(self):
        self.assertNotIn('track:"dub"', WATCH_NO_DUB)
        self.assertIn('track:"sub"', WATCH_NO_DUB)

    def test_search_requests_search_route_and_returns_items(self):
        items = self.extractor.search("frieren")
        self.assertEqual(self.requests[0][0], "https://miruro.cx/search?q=frieren")
        self.assertEqual(items[0]["id"], "miruro:wHWR9")

    def test_search_url_encodes_the_query(self):
        self.extractor.search("solo leveling & co")
        self.assertEqual(self.requests[0][0], "https://miruro.cx/search?q=solo+leveling+%26+co")

    def test_dub_search_drops_shows_without_dub(self):
        ids = [item["id"] for item in self.extractor.search("frieren", dub=True)]
        self.assertEqual(ids, ["miruro:wHWR9"])

    def test_list_episodes_reads_watch_page_for_episode_one(self):
        episodes = self.extractor.list_episodes("miruro:wHWR9")
        self.assertEqual(self.requests[0][0], "https://miruro.cx/watch/wHWR9/x?ep=1")
        self.assertEqual(episodes, ["1", "2", "3", "12.5"])

    def test_title_is_resolved_through_search(self):
        self.extractor.list_episodes("Frieren")
        self.assertEqual(
            [url for url, _ in self.requests],
            ["https://miruro.cx/search?q=Frieren", "https://miruro.cx/watch/wHWR9/x?ep=1"],
        )

    def test_sub_prefers_softsub_and_returns_origin_and_english_vtt(self):
        result = self.extractor.get_episode("miruro:wHWR9", "1")
        self.assertEqual(self.requests[0][0], "https://miruro.cx/watch/wHWR9/x?ep=1")
        self.assertEqual(result["url"], "https://cdn1.example/m.m3u8")
        self.assertEqual(result["origin"], "https://ultracloud.example")
        self.assertEqual(result["referer"], "https://ultracloud.example/")
        self.assertEqual(result["subtitle_url"], "https://subs.example/en.vtt")
        self.assertEqual(result["subtitle_lang"], "en")
        self.assertEqual(result["audio_lang"], "ja")
        self.assertEqual(result["candidate_id"], "miruro:icarus-3-1")
        self.assertEqual(result["extractor"], "miruro")
        self.assertEqual(result["ext"], "m3u8")
        self.assertEqual(result["episode_url"], "https://miruro.cx/watch/wHWR9/x?ep=1")

    def test_unreachable_servers_are_skipped(self):
        self.failing = {"icarus-3-1"}
        result = self.extractor.get_episode("miruro:wHWR9", "1")
        self.assertEqual(result["server_id"], "Vidstream-1")
        self.assertEqual(result["origin"], "")

    def test_falls_back_to_hardsub_track_when_softsub_servers_fail(self):
        self.failing = {"icarus-3-1", "Vidstream-1"}
        result = self.extractor.get_episode("miruro:wHWR9", "1")
        self.assertEqual(result["server_id"], "HD-1")
        self.assertEqual(result["subtitle_url"], "")
        self.assertEqual(result["subtitle_lang"], "")

    def test_dub_uses_dub_track_and_english_audio(self):
        result = self.extractor.get_episode("miruro:wHWR9", "1", dub=True)
        self.assertEqual(result["audio_lang"], "en")
        self.assertEqual(result["url"], "https://cdn4.example/m.m3u8")

    def test_missing_dub_track_raises_clear_error(self):
        self.watch_page = WATCH_NO_DUB
        with self.assertRaises(RuntimeError) as ctx:
            self.extractor.get_episode("miruro:wHWR9", "1", dub=True)
        self.assertIn("doblaje", str(ctx.exception))

    def test_all_servers_failing_raises(self):
        self.failing = {"icarus-3-1", "Vidstream-1", "HD-1"}
        with self.assertRaises(RuntimeError) as ctx:
            self.extractor.get_episode("miruro:wHWR9", "1")
        self.assertIn("ningún servidor", str(ctx.exception))

    def test_cloudflare_page_raises_clear_error(self):
        self.extractor._request_text = lambda *a, **k: "<title>Just a moment...</title>"
        with self.assertRaises(RuntimeError) as ctx:
            self.extractor.get_episode("miruro:wHWR9", "1")
        self.assertIn("Cloudflare", str(ctx.exception))
        with self.assertRaises(RuntimeError):
            self.extractor.search("frieren")

    def test_list_and_resolve_servers(self):
        candidates = self.extractor.list_episode_servers("miruro:wHWR9", "1")
        self.assertEqual(
            [c.candidate_id for c in candidates],
            ["miruro:icarus-3-1", "miruro:Vidstream-1"],
        )
        self.assertTrue(all(c.status == "available" for c in candidates))
        for server_id in ("Vidstream-1", "miruro:Vidstream-1"):
            result = self.extractor.resolve_episode_server("miruro:wHWR9", "1", server_id)
            self.assertEqual(result["server_id"], "Vidstream-1")
        with self.assertRaises(ValueError):
            self.extractor.resolve_episode_server("miruro:wHWR9", "1", "nope")

    def test_extract_accepts_watch_urls(self):
        result = self.extractor.extract("https://miruro.cx/watch/wHWR9/frieren?ep=2")
        self.assertEqual(self.requests[0][0], "https://miruro.cx/watch/wHWR9/x?ep=2")
        self.assertEqual(result["extractor"], "miruro")


if __name__ == "__main__":
    unittest.main()
