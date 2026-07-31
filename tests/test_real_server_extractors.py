import unittest
from unittest.mock import Mock

from extractors.animeav1 import AnimeAV1Extractor
from extractors.animefenix import AnimeFenixExtractor
from extractors.animeflv import AnimeFLVExtractor
from extractors.gogoanime import GogoanimeExtractor
from extractors.jkanime import JkanimeExtractor
from extractors.monoschino import MonoschinoExtractor
from extractors.tioanime import TioAnimeExtractor


class RealExtractorServerFixtureTests(unittest.TestCase):
    """Exercise every real episode-server discovery path without network."""

    def fixtures(self):
        cases = []

        extractor = JkanimeExtractor()
        extractor._series_url = Mock(return_value="https://jkanime.net/frieren/")
        extractor._download_webpage = Mock(return_value="""
            <iframe src="/voe/embed/a?token=one&amp;x=2"></iframe>
            <iframe src="https://www.mp4upload.com/embed-b.html?key=two"></iframe>
        """)
        cases.append((extractor, "https://jkanime.net/frieren/3/", False))

        extractor = AnimeFLVExtractor()
        extractor._series_url = Mock(
            return_value=f"{extractor.base_url}/anime/frieren"
        )
        extractor._download_webpage = Mock(return_value=r'''
            <script>var videos = {
              "SUB": [
                {"code": "<iframe src=\"/voe/embed/a?token=one\"></iframe>"},
                {"url": "https:\/\/www.mp4upload.com\/embed-b.html?key=two"}
              ],
              "DUB": [{"url": "https://voe.sx/e/dub-only"}]
            };</script>
        ''')
        extractor._get_iframes_from_ajax = Mock(return_value=[])
        cases.append((
            extractor,
            f"{extractor.base_url}/ver/frieren-3",
            True,
        ))

        extractor = AnimeFenixExtractor()
        extractor._series_url = Mock(
            return_value=f"{extractor.base_url}/frieren"
        )
        extractor._download_webpage = Mock(return_value=r'''
            <iframe src="//voe.sx/e/a?token=one"></iframe>
            <script>
              var tabs = ["https://www.mp4upload.com/embed-b.html?key=two"];
            </script>
        ''')
        cases.append((
            extractor,
            f"{extractor.base_url}/ver/frieren-3",
            False,
        ))

        extractor = TioAnimeExtractor()
        extractor._series_url = Mock(
            return_value=f"{extractor.base_url}/anime/frieren"
        )
        extractor._download_webpage = Mock(return_value=r'''
            <script>videos = [
              ["Voe", "/voe/embed/a?token=one"],
              ["MP4Upload", "https:\/\/www.mp4upload.com\/embed-b.html?key=two"]
            ];</script>
        ''')
        cases.append((
            extractor,
            f"{extractor.base_url}/ver/frieren-3",
            False,
        ))

        extractor = AnimeAV1Extractor()
        extractor._series_url = Mock(
            return_value=f"{extractor.base_url}/media/frieren"
        )
        extractor._download_webpage = Mock(return_value=r'''
            <script>const player = {embeds: {
              SUB: [
                {url: "/voe/embed/a?token=one"},
                {url: "https:\/\/www.mp4upload.com\/embed-b.html?key=two"}
              ],
              DUB: [{url: "https://voe.sx/e/dub-only"}]
            }};</script>
        ''')
        cases.append((
            extractor,
            f"{extractor.base_url}/media/frieren/3",
            True,
        ))

        extractor = MonoschinoExtractor()
        extractor._series_url = Mock(
            return_value=f"{extractor.base_url}/anime/frieren/"
        )
        extractor._download_webpage = Mock(return_value="""
            <iframe src="/voe/embed/a?token=one&amp;x=2"></iframe>
            <iframe src="https://www.mp4upload.com/embed-b.html?key=two"></iframe>
        """)
        cases.append((
            extractor,
            f"{extractor.base_url}/ver/frieren-3",
            True,
        ))

        extractor = GogoanimeExtractor()
        series_url = "https://gogoanime.or.at/anime/frieren/"
        episode_url = "https://gogoanime.or.at/frieren-episode-3/"
        extractor._normalize_series_url = Mock(return_value=series_url)
        extractor.episodes = Mock(return_value=[
            {"episode": "3", "url": episode_url}
        ])
        extractor._download_webpage = Mock(return_value="""
            <iframe src="/voe/embed/a?token=one&amp;x=2"></iframe>
            <iframe src="https://www.mp4upload.com/embed-b.html?key=two"></iframe>
        """)
        cases.append((extractor, episode_url, True))
        return cases

    def test_real_discovery_url_labels_resolution_and_public_protocol(self):
        for extractor, expected_episode_url, allows_dub in self.fixtures():
            with self.subTest(source=extractor.site_name):
                candidates = extractor.list_episode_servers("fixture", "3")
                context = extractor._episode_server_context("fixture", "3")
                self.assertEqual(context["episode_url"], expected_episode_url)
                self.assertEqual(len(candidates), 2)
                self.assertEqual(
                    [item.server_label for item in candidates],
                    ["Voe", "MP4Upload"],
                )
                self.assertTrue(candidates[0].iframe_url.startswith("https://"))
                self.assertEqual(
                    candidates[0].referer, expected_episode_url
                )
                public = "\n".join(
                    "\t".join(item.public_fields()) for item in candidates
                )
                self.assertNotIn("http", public)
                self.assertNotIn("token", public)
                self.assertNotIn("key=two", public)

                calls = []

                def resolve(url, referer, index, cancel_event=None):
                    calls.append(url)
                    return "https://media.invalid/video.m3u8", url

                extractor._process_single_iframe = resolve
                selected = extractor.resolve_episode_server(
                    "fixture", "3", candidates[1].candidate_id
                )
                self.assertEqual(calls, [candidates[1].iframe_url])
                self.assertEqual(selected["referer"], candidates[1].iframe_url)
                self.assertEqual(selected["ext"], "m3u8")
                with self.assertRaises(ValueError):
                    extractor.resolve_episode_server(
                        "fixture", "3", f"{extractor.site_name}:missing"
                    )

                if not allows_dub:
                    with self.assertRaises(RuntimeError):
                        extractor.list_episode_servers(
                            "fixture", "3", dub=True
                        )

    def test_real_paths_report_html_without_servers(self):
        for extractor, _, _ in self.fixtures():
            with self.subTest(source=extractor.site_name):
                extractor._download_webpage = Mock(
                    return_value="<html>No video servers</html>"
                )
                if isinstance(extractor, AnimeFLVExtractor):
                    extractor._get_iframes_from_ajax = Mock(return_value=[])
                with self.assertRaises(RuntimeError):
                    extractor.list_episode_servers("fixture", "3")

    def test_each_real_path_discovers_a_single_embed(self):
        for extractor, _, _ in self.fixtures():
            with self.subTest(source=extractor.site_name):
                if isinstance(extractor, AnimeFLVExtractor):
                    html = (
                        '<script>var videos = {"SUB": '
                        '[{"url": "/voe/embed/only?token=one"}], '
                        '"DUB": [{"url": "/voe/embed/dub"}]};</script>'
                    )
                elif isinstance(extractor, TioAnimeExtractor):
                    html = (
                        '<script>videos = '
                        '[["Voe", "/voe/embed/only?token=one"]];</script>'
                    )
                elif isinstance(extractor, AnimeAV1Extractor):
                    html = (
                        '<script>const p={embeds:{SUB:['
                        '{url:"/voe/embed/only?token=one"}],DUB:['
                        '{url:"/voe/embed/dub"}]}};</script>'
                    )
                else:
                    html = (
                        '<iframe src="/voe/embed/only?token=one"></iframe>'
                    )
                extractor._download_webpage = Mock(return_value=html)
                candidates = extractor.list_episode_servers(
                    "fixture", "3"
                )
                self.assertEqual(len(candidates), 1)
                self.assertEqual(candidates[0].server_label, "Voe")

    def test_dub_and_sub_embeds_are_kept_separate_where_exposed(self):
        for extractor, _, allows_dub in self.fixtures():
            if not allows_dub or not isinstance(
                extractor, (AnimeFLVExtractor, AnimeAV1Extractor)
            ):
                continue
            with self.subTest(source=extractor.site_name):
                sub = extractor.list_episode_servers(
                    "fixture", "3", dub=False
                )
                dub = extractor.list_episode_servers(
                    "fixture", "3", dub=True
                )
                self.assertEqual(len(sub), 2)
                self.assertEqual(len(dub), 1)
                self.assertNotEqual(
                    sub[0].iframe_url, dub[0].iframe_url
                )


if __name__ == "__main__":
    unittest.main()
