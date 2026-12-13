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


class AnimeAV1ServerOrderTests(unittest.TestCase):
    """Servers that answer go first; zilla (bot-protected segments) and the rest stay as fallback."""

    PAGE = r'''
        <script>const player = {embeds: {
          SUB: [
            {url: "https://player.zilla-networks.com/play/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
            {url: "https://voe.sx/e/abc"},
            {url: "https://www.yourupload.com/embed/xyz"},
            {url: "https://www.mp4upload.com/embed-b.html"}
          ],
          DUB: []
        }};</script>
    '''

    def extractor(self, working):
        e = AnimeAV1Extractor()
        e._log = lambda *a, **k: None
        tried = []
        e._download_webpage = Mock(side_effect=lambda url, **kw: self.PAGE if "animeav1.com" in url else "")

        def iframes(urls, base):
            tried.extend(urls)
            for u in urls:
                if any(w in u for w in working):
                    return "https://cdn.example/video.mp4", u
            return None, None

        def ytdlp(url, referer=None):
            tried.append("yt-dlp:" + url)
            return "https://cdn.example/video.mp4" if any(w in url for w in working) else None

        e._extract_video_from_iframes = Mock(side_effect=iframes)
        e._get_url_via_ytdlp = Mock(side_effect=ytdlp)
        return e, tried

    def test_known_good_servers_are_tried_before_zilla_and_others(self):
        e, tried = self.extractor(working=("yourupload",))
        result = e._extract_matched(f"{e.base_url}/media/frieren/1")
        self.assertEqual(result["formats"][0]["http_headers"]["Referer"], "https://www.yourupload.com/embed/xyz")
        self.assertFalse(any("zilla" in t or "voe" in t for t in tried), tried)

    def test_falls_back_to_zilla_and_others_when_fast_servers_fail(self):
        e, tried = self.extractor(working=("voe",))
        result = e._extract_matched(f"{e.base_url}/media/frieren/1")
        self.assertEqual(result["formats"][0]["http_headers"]["Referer"], "https://voe.sx/e/abc")
        self.assertTrue(any("mp4upload" in t for t in tried))


class IframeVideoRegexTests(unittest.TestCase):
    """A host name that merely contains "mp4" (mp4upload.com) must not make a stylesheet look like a video."""

    MP4UPLOAD_PAGE = """<html><head><title>4468_11_SUB.mp4</title>
        <link rel="stylesheet" href="https://www.mp4upload.com/player/vjs10/m4.css?15">
        <script src="https://www.mp4upload.com/player/vjs10/player.js?4"></script></head></html>"""

    def run_iframe(self, page):
        e = AnimeAV1Extractor()
        e._log = lambda *a, **k: None
        e._download_webpage = Mock(return_value=page)
        e._get_url_via_ytdlp = Mock(return_value="https://a4.mp4upload.com:183/d/x/video.mp4")
        return e._process_single_iframe("https://www.mp4upload.com/embed-x.html", "https://animeav1.com/media/a/1", 1)

    def test_mp4upload_assets_are_not_taken_for_the_video(self):
        url = self.run_iframe(self.MP4UPLOAD_PAGE)[0]
        self.assertEqual(url, "https://a4.mp4upload.com:183/d/x/video.mp4")

    def test_real_video_links_still_match(self):
        for page, expected in [
            ('player.src({src: "https://cdn.test/v/video.mp4?token=1"})', "https://cdn.test/v/video.mp4?token=1"),
            ('var a = "https://cdn.test/hls/master.m3u8";', "https://cdn.test/hls/master.m3u8"),
            ('file: "https://cdn.test/a.mp4"', "https://cdn.test/a.mp4"),
        ]:
            with self.subTest(page=page):
                url = self.run_iframe(page)[0]
                self.assertEqual(url, expected)
