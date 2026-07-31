import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

from extractors import AnimeExtractor
from extractors.base import BaseAnimeExtractor


def source_class(
    name,
    *,
    titles,
    episodes=("1", "3"),
    embeds=("https://voe.sx/e/a",),
    supports_dub=False,
    error=None,
):
    class FixtureSource(BaseAnimeExtractor):
        site_name = name
        _VALID_URL = r"$^"
        calls = []

        def search(self, title, dub=False):
            type(self).calls.append(("search", title, dub))
            if error:
                raise RuntimeError(error)
            return [
                {
                    "id": f"{name}:{name}-{index}",
                    "title": item,
                    "total_episodes": len(episodes),
                    "extractor": name,
                }
                for index, item in enumerate(titles)
            ]

        def list_episodes(self, title_or_id, dub=False):
            type(self).calls.append(("episodes", title_or_id, dub))
            if error:
                raise RuntimeError(error)
            return list(episodes)

        def _episode_server_context(self, title_or_id, episode, dub=False):
            type(self).calls.append(("servers", title_or_id, episode, dub))
            if error:
                raise RuntimeError(error)
            return {
                "episode_url": f"https://{name}.invalid/episode/{episode}",
                "iframe_urls": list(embeds),
            }

        def get_episode(self, title_or_id, episode, dub=False):
            type(self).calls.append(("get", title_or_id, episode, dub))
            if error:
                raise RuntimeError(error)
            return {
                "url": f"https://media.invalid/{name}/{episode}.m3u8",
                "referer": f"https://{name}.invalid/",
                "extractor": name,
            }

        def _resolve_server_candidate(self, candidate, context):
            type(self).calls.append(("resolve", candidate.candidate_id))
            return replace(
                candidate,
                direct_url=f"https://media.invalid/{name}.m3u8",
                status="resolved",
            )

    FixtureSource.supports_dub = supports_dub
    return FixtureSource


class SourceSelectionTests(unittest.TestCase):
    def test_same_episode_available_across_sources_with_server_counts(self):
        one = source_class("animeflv", titles=("Frieren",))
        many = source_class(
            "animefenix",
            titles=("Frieren",),
            embeds=(
                "https://voe.sx/e/a",
                "https://www.mp4upload.com/embed-b.html",
            ),
        )
        results = AnimeExtractor((many, one)).list_episode_sources(
            "Frieren", "3", title="Frieren"
        )
        self.assertEqual(
            [(item.source_id, item.status, item.server_count) for item in results],
            [
                ("animeflv", "available", 1),
                ("animefenix", "available", 2),
            ],
        )

    def test_unavailable_error_and_ambiguous_are_distinct(self):
        unavailable = source_class(
            "animeflv", titles=("Frieren",), episodes=("1",)
        )
        offline = source_class(
            "animefenix", titles=("Frieren",), error="offline"
        )
        ambiguous = source_class(
            "tioanime",
            titles=("Frieren Season Two", "Frieren Part Two"),
        )
        results = AnimeExtractor(
            (unavailable, offline, ambiguous)
        ).list_episode_sources("Frieren 2", "3", title="Frieren 2")
        by_source = {item.source_id: item for item in results}
        self.assertEqual(by_source["animeflv"].status, "unavailable")
        self.assertEqual(by_source["animefenix"].status, "error")
        self.assertIn(
            by_source["tioanime"].status, {"ambiguous", "unavailable"}
        )

    def test_similar_seasons_and_movie_are_rejected(self):
        source = source_class(
            "animeflv",
            titles=(
                "Solo Leveling Season 1",
                "Solo Leveling Season 2",
                "Solo Leveling Movie",
            ),
        )
        result = AnimeExtractor((source,)).list_episode_sources(
            "Solo Leveling Season 2",
            "3",
            title="Solo Leveling Season 2",
        )[0]
        self.assertTrue(result.available)
        self.assertEqual(result.anime_title, "Solo Leveling Season 2")

        wrong_only = source_class(
            "animefenix",
            titles=("Solo Leveling Season 1", "Solo Leveling Movie"),
        )
        rejected = AnimeExtractor((wrong_only,)).list_episode_sources(
            "Solo Leveling Season 2",
            "3",
            title="Solo Leveling Season 2",
        )[0]
        self.assertFalse(rejected.available)
        self.assertEqual(rejected.status, "unavailable")

    def test_sub_and_dub_source_orders_remain_separate(self):
        sub_only = source_class("jkanime", titles=("Dragon Ball",))
        dubbed = source_class(
            "animeflv",
            titles=("Dragon Ball Latino",),
            supports_dub=True,
        )
        results = AnimeExtractor((sub_only, dubbed)).list_episode_sources(
            "Dragon Ball", "3", title="Dragon Ball", dub=True
        )
        self.assertEqual([item.source_id for item in results], ["animeflv"])

    def test_manual_source_has_no_silent_fallback(self):
        offline = source_class(
            "animeflv", titles=("Frieren",), error="offline"
        )
        fallback = source_class("animefenix", titles=("Frieren",))
        fallback.calls = []
        with self.assertRaisesRegex(RuntimeError, "animeflv"):
            AnimeExtractor((offline, fallback)).get_episode(
                "Frieren",
                "3",
                title="Frieren",
                source="animeflv",
            )
        self.assertFalse(
            any(call[0] == "get" for call in fallback.calls)
        )

    def test_simple_server_id_is_ambiguous_across_sources(self):
        first = source_class("animeflv", titles=("Frieren",))
        second = source_class("animefenix", titles=("Frieren",))
        with self.assertRaisesRegex(
            ValueError, "animeflv:voe.*animefenix:voe"
        ):
            AnimeExtractor((first, second)).resolve_episode_server(
                "Frieren", "3", "voe", title="Frieren"
            )
        result = AnimeExtractor((first, second)).resolve_episode_server(
            "Frieren", "3", "animefenix:voe", title="Frieren"
        )
        self.assertEqual(result["source"], "animefenix")

    def test_source_workers_are_cleaned_after_repeated_queries(self):
        source = source_class("animeflv", titles=("Frieren",))
        before = {
            thread.ident
            for thread in threading.enumerate()
            if thread.name.startswith("animux-source")
        }
        for _ in range(8):
            AnimeExtractor((source,)).list_episode_sources(
                "Frieren", "3", title="Frieren"
            )
        after = {
            thread.ident
            for thread in threading.enumerate()
            if thread.name.startswith("animux-source")
        }
        self.assertEqual(after, before)

    def test_next_episode_can_prioritize_last_successful_server_in_memory(self):
        source = source_class(
            "animeflv",
            titles=("Frieren",),
            embeds=(
                "https://voe.sx/e/first",
                "https://voe.sx/e/second",
            ),
        )
        orchestrator = AnimeExtractor((source,))
        extractor = orchestrator._extractors[0]
        candidates = extractor.list_episode_servers(
            "animeflv:id", "3"
        )
        preferred = candidates[1].candidate_id

        def choose(candidates, **kwargs):
            return candidates[0], []

        source.calls = []
        with patch("extractors.choose_stable_stream", side_effect=choose):
            result = orchestrator.get_episode(
                "animeflv:id",
                "3",
                title="Frieren",
                stream_profile="stable",
                preferred_server=preferred,
            )
        resolve_calls = [
            call[1] for call in source.calls if call[0] == "resolve"
        ]
        self.assertEqual(resolve_calls[0], preferred)
        self.assertEqual(result["candidate_id"], preferred)
        self.assertNotIn("stable_quality", result)


if __name__ == "__main__":
    unittest.main()
