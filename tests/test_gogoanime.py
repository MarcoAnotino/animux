import unittest
from unittest.mock import Mock, patch
import urllib.parse
from extractors.gogoanime import GogoanimeExtractor


class TestGogoanimeExtractor(unittest.TestCase):
    def setUp(self):
        self.extractor = GogoanimeExtractor()
        self.extractor._log = Mock()  # silenciar logs

    SEARCH_HTML = """
    <html>
        <body>
            <div class="items">
                <a href="/anime/ore-dake-level-up-na-ken/">Ore dake Level Up na Ken</a>
                <a href="/anime/solo-leveling/">Solo Leveling</a>
                <a href="/anime/one-piece/">One Piece</a>
            </div>
        </body>
    </html>
    """

    SERIES_HTML = """
    <html>
        <body>
            <div class="eplister">
                <ul>
                    <li><a href="/ore-dake-level-up-na-ken-episode-4/"><div class="epl-num">4</div></a></li>
                    <li><a href="/ore-dake-level-up-na-ken-episode-3/"><div class="epl-num">3</div></a></li>
                    <li><a href="/ore-dake-level-up-na-ken-episode-2/"><div class="epl-num">2</div></a></li>
                    <li><a href="/ore-dake-level-up-na-ken-episode-1/"><div class="epl-num">1</div></a></li>
                </ul>
            </div>
        </body>
    </html>
    """

    EPISODE_HTML = """
    <html>
        <body>
            <iframe src="https://megaplay.buzz/stream/mal/59970/13/sub?autostart=true"></iframe>
        </body>
    </html>
    """

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_search(self, mock_download):
        mock_download.return_value = self.SEARCH_HTML
        with patch.object(GogoanimeExtractor, 'episodes') as mock_episodes:
            mock_episodes.return_value = [
                {"url": "https://gogoanime.or.at/ore-dake-level-up-na-ken-episode-1/", "episode": "1"},
                {"url": "https://gogoanime.or.at/ore-dake-level-up-na-ken-episode-2/", "episode": "2"},
                {"url": "https://gogoanime.or.at/ore-dake-level-up-na-ken-episode-3/", "episode": "3"},
            ]
            results = self.extractor.search("ore dake level")
            expected_url = self.extractor.base_url + "/?s=ore+dake+level"
            self.assertEqual(mock_download.call_args_list[0].args, (expected_url,))
            self.assertEqual(
                mock_download.call_args_list[1].args,
                (self.extractor.base_url + "/anime/list-mode/",),
            )
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]['id'], f"gogoanime:{self.extractor.base_url}/anime/ore-dake-level-up-na-ken/")
            self.assertEqual(results[0]['title'], "Ore dake Level Up na Ken")
            self.assertEqual(results[0]['total_episodes'], 3)
            self.assertEqual(mock_episodes.call_count, 1)

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_list_mode_separates_sub_and_english_dub(self, mock_download):
        list_html = """
        <a href="/anime/solo-leveling/">Solo Leveling</a>
        <a href="/anime/solo-leveling-dub/">Solo Leveling (Dub)</a>
        <a href="/anime/solo-leveling-season-2-arise-from-the-shadow/">Solo Leveling Season 2: Arise from the Shadow</a>
        <a href="/anime/solo-leveling-season-2-arise-from-the-shadow-dub/">Solo Leveling Season 2: Arise from the Shadow (Dub)</a>
        """
        mock_download.side_effect = ["<html></html>", list_html, "<html></html>", list_html]
        with patch.object(GogoanimeExtractor, 'episodes', return_value=[{"url": "x", "episode": "1"}]):
            sub = self.extractor.search("solo leveling", dub=False)
            dub = self.extractor.search("solo leveling", dub=True)
        self.assertTrue(sub)
        self.assertTrue(dub)
        self.assertEqual(sub[0]["title"], "Solo Leveling")
        self.assertEqual(dub[0]["title"], "Solo Leveling (Dub)")
        self.assertTrue(all("(Dub)" not in item["title"] for item in sub))
        self.assertTrue(all("(Dub)" in item["title"] for item in dub))

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_list_episodes(self, mock_download):
        mock_download.return_value = self.SERIES_HTML
        episodes = self.extractor.list_episodes("ore-dake-level-up-na-ken")
        expected_url = f"{self.extractor.base_url}/anime/ore-dake-level-up-na-ken/"
        mock_download.assert_called_once_with(expected_url)
        self.assertEqual(episodes, ['1', '2', '3', '4'])

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_extract(self, mock_download):
        mock_download.return_value = self.EPISODE_HTML

        test_url = "https://gogoanime.or.at/that-time-i-got-reincarnated-as-a-slime-season-4-episode-13/"
        result = self.extractor.extract(test_url)

        self.assertEqual(mock_download.call_args_list[0].args, (test_url,))
        formats = result['formats']

        self.assertEqual(len(formats), 1)
        self.assertEqual(formats[0]['format_id'], "megaplay-direct")
        self.assertEqual(formats[0]['ext'], "html")
        self.assertEqual(formats[0]['url'], "https://megaplay.buzz/stream/mal/59970/13/sub?autostart=true")
        self.assertEqual(formats[0]['http_headers']['Referer'], test_url)
        self.assertEqual(result['extractor'], 'gogoanime')

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_extract_no_servers(self, mock_download):
        mock_download.return_value = "<html><body>No servers</body></html>"
        test_url = "https://gogoanime.or.at/ore-dake-level-up-na-ken-episode-1/"
        with self.assertRaisesRegex(RuntimeError, "No se pudo extraer ningún iframe inicial"):
            self.extractor.extract(test_url)

    @patch.object(GogoanimeExtractor, '_download_webpage')
    def test_list_episodes_no_episodes(self, mock_download):
        mock_download.return_value = "<html><body>No episodes</body></html>"
        self.assertEqual(self.extractor.list_episodes("some-series"), [])


if __name__ == "__main__":
    unittest.main()


