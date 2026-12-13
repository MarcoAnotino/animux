
import contextlib
import io
import unittest

import extractor as extractor_cli
from extractor import AnimeExtractor, parse_command_options
from extractors.base import SUPPORTED_SOURCES, _split_source_id


def fake_source(name, calls, results=False, supports_dub=False):
    class Extractor:
        site_name = name
        _VALID_URL = r"$^"

        def search(self, title, dub=False):
            calls.append(f"{name}-search")
            if not results:
                return []
            return [{
                "id": f"{name}:https://example.invalid/{name}/{title}",
                "title": title,
                "total_episodes": 12,
                "extractor": name,
            }]

        def list_episodes(self, title_or_id, dub=False):
            return ["1"]

        def get_episode(self, title_or_id, episode, dub=False):
            calls.append(name)
            if not results:
                raise RuntimeError("offline")
            return {
                "url": f"https://media.invalid/{name}/{episode}.m3u8",
                "referer": f"https://example.invalid/{name}/",
                "extractor": name,
            }

    Extractor.supports_dub = supports_dub
    return Extractor


class TestSourceIds(unittest.TestCase):
    def test_all_supported_prefixes_are_split(self):
        self.assertEqual(
            set(SUPPORTED_SOURCES),
            {
                "jkanime", "animeflv", "animeav1", "tioanime",
                "animefenix", "monoschino", "gogoanime", "anidb", "anizone", "miruro",
            },
        )
        for source in SUPPORTED_SOURCES:
            self.assertEqual(
                _split_source_id(f"{source}:https://example.invalid/a"),
                (source, "https://example.invalid/a"),
            )


class TestLanguageFallback(unittest.TestCase):
    def test_spanish_sub_order(self):
        calls = []
        classes = tuple(
            fake_source(name, calls, results=name == "animeav1")
            for name in (
                "animeav1", "tioanime", "animefenix", "animeflv", "jkanime"
            )
        )
        results = AnimeExtractor(classes).search("Frieren", lang="es")
        # AnimeAV1 right after JKAnime: in Dec 2026 AnimeFLV, AnimeFenix and TioAnime found nothing
        # for three popular series, so they only cost time before it.
        self.assertEqual(calls, ["jkanime-search", "animeav1-search"])
        self.assertEqual(results[0]["extractor"], "animeav1")

    def test_spanish_orders_put_animeav1_first_among_working_sources(self):
        from extractors import SOURCE_ORDER
        self.assertEqual(
            SOURCE_ORDER[("es", False)], ("jkanime", "animeav1", "animeflv", "animefenix", "tioanime")
        )
        self.assertEqual(SOURCE_ORDER[("es", True)], ("animeav1", "monoschino", "animeflv"))

    def test_spanish_dub_falls_back_to_monoschino_then_animeflv(self):
        calls = []
        classes = (
            fake_source("jkanime", calls),
            fake_source("monoschino", calls, supports_dub=True),
            fake_source("animeflv", calls, results=True, supports_dub=True),
            fake_source("animeav1", calls, supports_dub=True),
        )
        results = AnimeExtractor(classes).search("Dragon Ball", dub=True)
        self.assertEqual(calls, ["animeav1-search", "monoschino-search", "animeflv-search"])
        self.assertEqual(results[0]["extractor"], "animeflv")

    def test_spanish_dub_starts_with_animeav1_and_skips_sub_sources(self):
        calls = []
        classes = (
            fake_source("jkanime", calls),
            fake_source("animefenix", calls),
            fake_source("monoschino", calls, supports_dub=True),
            fake_source("animeflv", calls, results=True, supports_dub=True),
            fake_source("animeav1", calls, results=True, supports_dub=True),
        )
        results = AnimeExtractor(classes).search("Dragon Ball", dub=True)
        self.assertEqual(calls, ["animeav1-search"])
        self.assertEqual(results[0]["extractor"], "animeav1")

    def test_english_order_is_miruro_anizone_gogoanime(self):
        from extractors import SOURCE_ORDER
        self.assertEqual(SOURCE_ORDER[("en", False)], ("miruro", "anizone", "gogoanime"))
        self.assertEqual(SOURCE_ORDER[("en", True)], ("miruro", "anizone", "gogoanime"))

    def test_english_skips_retired_anidb_and_prefers_miruro_anizone_then_gogoanime(self):
        # anidb.app shut down in 2026 and now redirects to an app landing page.
        calls = []
        classes = (
            fake_source("miruro", calls, results=False, supports_dub=True),
            fake_source("jkanime", calls, results=True),
            fake_source("gogoanime", calls, results=True, supports_dub=True),
            fake_source("anidb", calls, results=False, supports_dub=True),
            fake_source("anizone", calls, results=False, supports_dub=True),
        )
        results = AnimeExtractor(classes).search("Solo Leveling", lang="en")
        self.assertEqual(calls, ["miruro-search", "anizone-search", "gogoanime-search"])
        self.assertEqual(results[0]["extractor"], "gogoanime")

    def test_saved_anidb_ids_fall_back_by_title_without_calling_anidb(self):
        calls = []
        classes = (
            fake_source("anidb", calls, results=True, supports_dub=True),
            fake_source("anizone", calls, results=True, supports_dub=True),
        )
        result = AnimeExtractor(classes).get_episode(
            "anidb:solo-leveling-4883", "1", title="Solo Leveling", lang="en"
        )
        self.assertNotIn("anidb", calls)
        self.assertNotIn("anidb-search", calls)
        self.assertEqual(result["extractor"], "anizone")

    def test_saved_anidb_ids_list_episodes_using_title_without_numeric_suffix(self):
        searched = []

        class AniZone:
            site_name = "anizone"
            supports_dub = True
            _VALID_URL = r"$^"

            def search(self, title, dub=False):
                searched.append(title)
                return [{"id": "anizone:x", "title": title, "extractor": "anizone"}]

            def list_episodes(self, ident, dub=False):
                return ["1", "2"]

        episodes = AnimeExtractor((AniZone,)).list_episodes(
            "anidb:solo-leveling-season-2-arise-from-the-shadow-4884", lang="en"
        )
        self.assertEqual(episodes, ["1", "2"])
        self.assertEqual(searched, ["solo leveling season 2 arise from the shadow"])

    def test_episode_falls_through_animeflv_to_animefenix(self):
        calls = []
        classes = (
            fake_source("jkanime", calls),
            fake_source("animeflv", calls),
            fake_source("animefenix", calls, results=True),
        )
        result = AnimeExtractor(classes).get_episode(
            "jkanime:https://jkanime.net/frieren/", "1", title="Frieren"
        )
        self.assertEqual(
            calls,
            ["jkanime", "animeflv-search", "animefenix-search", "animefenix"],
        )
        self.assertEqual(result["extractor"], "animefenix")

    def test_dub_episode_falls_from_monoschino_to_animeflv(self):
        calls = []
        classes = (
            fake_source("monoschino", calls, supports_dub=True),
            fake_source("animeflv", calls, results=True, supports_dub=True),
        )
        result = AnimeExtractor(classes).get_episode(
            "monoschino:https://monoschino2.com/anime/dragon-ball/",
            "1",
            dub=True,
            title="Dragon Ball",
        )
        self.assertEqual(
            calls, ["monoschino", "animeflv-search", "animeflv"]
        )
        self.assertEqual(result["extractor"], "animeflv")

    def test_cli_options_default_to_spanish(self):
        self.assertEqual(
            parse_command_options(["--dub", "Dragon", "Ball"]),
            ("es", True, ["Dragon", "Ball"]),
        )
        self.assertEqual(
            parse_command_options(["--lang", "en", "Solo Leveling"]),
            ("en", False, ["Solo Leveling"]),
        )


if __name__ == "__main__":
    unittest.main()




class EpisodeOutputTests(unittest.TestCase):
    def test_episode_output_prints_origin_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            extractor_cli.print_episode_result({
                "url": "https://x/m.m3u8", "extractor": "miruro",
                "referer": "https://r/", "origin": "https://r",
            })
        self.assertIn("origin >https://r", out.getvalue().splitlines())
