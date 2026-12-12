import html
import json
import pathlib
import unittest
from unittest.mock import Mock

from extractors import AnimeExtractor
from extractors.anizone import AniZoneExtractor


class AniZoneLivewireTests(unittest.TestCase):
    def test_parses_livewire_component_and_posts_search_update(self):
        snapshot = {
            "data": {"search": "", "paginators": [{"page": 1}, {"s": "arr"}]},
            "memo": {"id": "abc", "name": "pages.anime-index", "path": "anime", "method": "GET"},
            "checksum": "deadbeef",
        }
        encoded = html.escape(json.dumps(snapshot), quote=True)
        initial = (
            '<meta name="csrf-token" content="token123">'
            f'<div wire:snapshot="{encoded}" wire:id="abc"></div>'
            '<script data-update-uri="/livewire/update"></script>'
        )
        ex = AniZoneExtractor()
        ex._download_webpage = Mock(return_value=initial)
        ex._request_text = Mock(return_value=json.dumps({
            "components": [{"effects": {"html": '<a href="/anime/eu8bdgty">x</a>'}}]
        }))
        rendered = ex._livewire_search("solo leveling")
        self.assertIn("eu8bdgty", rendered)
        args, kwargs = ex._request_text.call_args
        self.assertEqual(args[0], "https://anizone.to/livewire/update")
        payload = json.loads(kwargs["data"].decode())
        self.assertEqual(payload["components"][0]["updates"]["search"], "solo leveling")
        self.assertEqual(kwargs["headers"]["X-CSRF-TOKEN"], "token123")

    def test_real_style_anmtitles_prefers_english(self):
        page = r'''<div x-data="{ anmTitles: JSON.parse('{\u00225\u0022:\u0022Ore dake Level Up na Ken\u0022,\u00221\u0022:\u0022Solo Leveling\u0022,\u002210\u0022:\u0022Solo Leveling\u0022}') }"></div>'''
        self.assertEqual(AniZoneExtractor._english_title(page), "Solo Leveling")


class DirectSourceRoutingTests(unittest.TestCase):
    def test_explicit_cross_source_uses_selected_provider_match(self):
        class FakeAniDB:
            site_name = "anidb"
            supports_dub = True
            def search(self, *a, **k): return []

        class FakeAniZone:
            site_name = "anizone"
            supports_dub = True
            def search(self, title, dub=False):
                return [{"id": "anizone:eu8bdgty", "title": "Solo Leveling", "extractor": "anizone"}]
            def list_episodes(self, ident, dub=False): return ["1", "2"]
            def get_episode(self, ident, episode, dub=False):
                return {"url": "https://cdn.example/master.m3u8", "extractor": "anizone"}

        ex = AnimeExtractor((FakeAniDB, FakeAniZone))
        result = ex.resolve_episode_source(
            "anizone", "anidb:solo-leveling-4883", "1",
            title="Solo Leveling", lang="en"
        )
        self.assertEqual(result["extractor"], "anizone")
        self.assertEqual(result["matched_title"], "Solo Leveling")

    def test_fallback_does_not_take_first_wrong_title(self):
        class First:
            site_name = "anidb"
            supports_dub = True
            def get_episode(self, *a, **k): raise RuntimeError("offline")

        class Second:
            site_name = "anizone"
            supports_dub = True
            def search(self, title, dub=False):
                return [
                    {"id": "anizone:wrong", "title": "Strongest Leveling", "extractor": "anizone"},
                    {"id": "anizone:right", "title": "Solo Leveling", "extractor": "anizone"},
                ]
            def list_episodes(self, ident, dub=False): return ["1"]
            def get_episode(self, ident, episode, dub=False):
                if ident != "anizone:right": raise AssertionError("wrong title selected")
                return {"url": "https://cdn.example/master.m3u8", "extractor": "anizone"}

        ex = AnimeExtractor((First, Second))
        result = ex.get_episode("anidb:solo-leveling-4883", "1", title="Solo Leveling", lang="en")
        self.assertEqual(result["extractor"], "anizone")


class ShellCrossSourceTest(unittest.TestCase):
    def test_shell_remaps_foreign_id_to_title_for_explicit_source(self):
        text = (pathlib.Path(__file__).resolve().parents[1] / "animux").read_text()
        self.assertIn('_animux_python_lookup="$extractor_title"', text)
        self.assertIn('python_extractor_stream "$_animux_python_lookup"', text)


if __name__ == '__main__':
    unittest.main()
