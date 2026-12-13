import pathlib
import unittest

from extractors.miruro_parse import (
    MiruroServer,
    is_cloudflare_challenge,
    normalize_origin,
    parse_episode_numbers,
    parse_search_items,
    parse_tracks,
)

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "miruro"
SEARCH = (FIXTURES / "search_frieren.html").read_text(encoding="utf-8")
WATCH = (FIXTURES / "watch_frieren_ep1.html").read_text(encoding="utf-8")


class MiruroParseTests(unittest.TestCase):
    def test_normalize_origin_keeps_scheme_and_host_only(self):
        self.assertEqual(normalize_origin("https://ultracloud.cc/"), "https://ultracloud.cc")
        self.assertEqual(normalize_origin("https://a.example/x/y?z=1"), "https://a.example")
        self.assertEqual(normalize_origin(""), "")

    def test_search_items(self):
        items = parse_search_items(SEARCH)
        self.assertEqual(items[0], {
            "id": "miruro:wHWR9", "title": "Frieren: Beyond Journey’s End",
            "total_episodes": 28, "sub_episodes": 28, "dub_episodes": 28,
            "anilist_id": "154587", "mal_id": "52991", "extractor": "miruro",
            "alternate_titles": ["Sousou no Frieren", "葬送のフリーレン"],
        })
        self.assertEqual(items[1]["title"], "Frieren Mini")
        self.assertEqual(items[1]["dub_episodes"], 0)

    def test_romaji_title_matches_miruro_item_in_orchestrator(self):
        # Titles saved from other sources are usually romaji.
        from extractors import AnimeExtractor
        item = parse_search_items(SEARCH)[0]
        self.assertGreaterEqual(AnimeExtractor._match_score("Sousou no Frieren", item), 0.58)
        self.assertEqual(parse_search_items(SEARCH)[1]["alternate_titles"], [])

    def test_episode_numbers_are_unique_sorted_and_keep_decimals(self):
        self.assertEqual(parse_episode_numbers(WATCH), ["1", "2", "3", "12.5"])

    def test_tracks_servers_headers_and_hoisted_subtitles(self):
        tracks = parse_tracks(WATCH)
        self.assertEqual(sorted(tracks), ["dub", "ssub", "sub"])
        first, second = tracks["ssub"]
        self.assertEqual(first, MiruroServer(
            "icarus-3-1", "https://ultracloud.example/", "https://ultracloud.example",
            "https://cdn1.example/m.m3u8", "https://subs.example/en.vtt",
        ))
        self.assertEqual(second.origin, "")
        self.assertEqual(second.subtitle_url, "https://subs.example/en.vtt")
        self.assertEqual(tracks["sub"][0].subtitle_url, "")
        self.assertEqual(tracks["dub"][0].hls_url, "https://cdn4.example/m.m3u8")

    def test_cloudflare_challenge_detection(self):
        self.assertTrue(is_cloudflare_challenge("<html><title>Just a moment...</title>"))
        self.assertFalse(is_cloudflare_challenge(WATCH))

    def test_garbage_pages_parse_to_empty(self):
        for parse in (parse_search_items, parse_episode_numbers):
            self.assertEqual(parse("<html>nothing</html>"), [])
        self.assertEqual(parse_tracks("<html>nothing</html>"), {})


if __name__ == "__main__":
    unittest.main()
