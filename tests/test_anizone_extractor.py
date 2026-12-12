import unittest
from unittest.mock import Mock

from extractors.anizone import AniZoneExtractor


class AniZoneExtractorTests(unittest.TestCase):
    def setUp(self):
        self.extractor = AniZoneExtractor()
        self.extractor._log = Mock()

    SERIES = r'''
    <html><head><title>Ore dake Level Up na Ken — AniZone</title></head><body>
    <div x-data="{ anmTitles: JSON.parse('{\u00225\u0022:\u0022Ore dake Level Up na Ken\u0022,\u00221\u0022:\u0022Solo Leveling\u0022}') }"></div>
    <img src="https://anizone.to/images/anime/solo.jpg">
    <a href="https://anizone.to/anime/eu8bdgty/1">Episode 1</a>
    <a href="https://anizone.to/anime/eu8bdgty/2">Episode 2</a>
    <a href="https://anizone.to/anime/eu8bdgty/12">Episode 12</a>
    <a wire:navigate href="https://anizone.to/anime/eu8bdgty/s1"><h3>Episode s1</h3></a>
    </body></html>
    '''

    EPISODE = r'''
    <html><body>
      <div x-data="vidstackPlayer(JSON.parse('{\u0022src\u0022:\u0022https:\\/\\/seiryuu.vid-cdn.xyz\\/abc\\/master.m3u8\u0022,\u0022subtitles\u0022:[{\u0022title\u0022:\u0022English - Forced\u0022,\u0022language\u0022:\u0022en\u0022,\u0022default\u0022:false,\u0022forced\u0022:\u0022yes\u0022,\u0022file\u0022:\u0022https:\\/\\/seiryuu.vid-cdn.xyz\\/abc\\/forced.ass\u0022},{\u0022title\u0022:\u0022English\u0022,\u0022language\u0022:\u0022en\u0022,\u0022default\u0022:true,\u0022forced\u0022:\u0022no\u0022,\u0022file\u0022:\u0022https:\\/\\/seiryuu.vid-cdn.xyz\\/abc\\/english.srt\u0022}]}'))"></div>
      <div><div>Audio:</div><div><span>English</span><span>Japanese</span></div></div>
      <div><div>Softsub:</div><div><span>English</span></div></div>
    </body></html>
    '''

    def test_series_metadata_uses_english_alias_cover_and_episode_count(self):
        item = self.extractor._series_metadata("eu8bdgty", page=self.SERIES)
        self.assertEqual(item["id"], "anizone:eu8bdgty")
        self.assertEqual(item["title"], "Solo Leveling")
        self.assertEqual(item["cover_url"], "https://anizone.to/images/anime/solo.jpg")
        self.assertEqual(item["total_episodes"], 3)

    def test_search_uses_anime_search_route_and_enriches_series(self):
        search_html = '''
        <a href="/anime/eu8bdgty">Solo</a>
        <a href="/anime/season2abc">Season 2</a>
        <a href="/anime/eu8bdgty/1">must ignore episode</a>
        '''
        season2 = self.SERIES.replace("eu8bdgty", "season2abc").replace(
            "Solo Leveling", "Solo Leveling Season 2"
        )
        def fetch(url, referer=None):
            if "?search=" in url:
                return search_html
            if url.endswith("/eu8bdgty"):
                return self.SERIES
            if url.endswith("/season2abc"):
                return season2
            return ""
        self.extractor._download_webpage = Mock(side_effect=fetch)
        results = self.extractor.search("solo leveling")
        self.assertEqual([x["id"] for x in results], ["anizone:eu8bdgty", "anizone:season2abc"])
        self.assertIn("/anime?search=solo+leveling", self.extractor._download_webpage.call_args_list[0].args[0])

    def test_list_episodes_uses_direct_episode_urls(self):
        self.extractor._download_webpage = Mock(return_value=self.SERIES)
        self.assertEqual(
            self.extractor.list_episodes("anizone:eu8bdgty"),
            ["1", "2", "12", "s1"],
        )
        self.assertEqual(
            self.extractor._episode_url_cache[("eu8bdgty", "1")],
            "https://anizone.to/anime/eu8bdgty/1",
        )

    def test_episode_entries_use_exact_wire_navigate_href_and_ignore_special_in_count(self):
        page = r'''
        <a wire:navigate="" href="https://anizone.to/anime/eu8bdgty/1" class="group">
          <h3>Episode 1<span> : I`m Used to It</span></h3>
        </a>
        <a wire:navigate href="https://anizone.to/anime/eu8bdgty/2"><h3>Episode 2</h3></a>
        <a wire:navigate href="https://anizone.to/anime/eu8bdgty/s1"><h3>Episode s1</h3></a>
        '''
        entries = self.extractor._episode_entries(page, "eu8bdgty")
        self.assertEqual([x["episode"] for x in entries], ["1", "2", "s1"])
        self.assertEqual(entries[0]["url"], "https://anizone.to/anime/eu8bdgty/1")
        self.assertEqual(entries[0]["title"], "I`m Used to It")
        item = self.extractor._series_metadata("eu8bdgty", page=page)
        self.assertEqual(item["total_episodes"], 2)

    def _playback_fetch(self, url, referer=None):
        if url == "https://anizone.to/anime/eu8bdgty":
            return self.SERIES
        if url == "https://anizone.to/anime/eu8bdgty/1":
            return self.EPISODE
        return ""

    def test_sub_mode_uses_japanese_audio_and_default_english_subtitle(self):
        self.extractor._download_webpage = Mock(side_effect=self._playback_fetch)
        result = self.extractor.get_episode("anizone:eu8bdgty", "1", dub=False)
        self.assertEqual(result["url"], "https://seiryuu.vid-cdn.xyz/abc/master.m3u8")
        self.assertEqual(result["subtitle_url"], "https://seiryuu.vid-cdn.xyz/abc/english.srt")
        self.assertIn("jpn", result["audio_lang"])
        self.assertEqual(result["server_label"], "VARYG")

    def test_dub_mode_requires_and_selects_english_audio(self):
        self.extractor._download_webpage = Mock(side_effect=self._playback_fetch)
        result = self.extractor.get_episode("anizone:eu8bdgty", "1", dub=True)
        self.assertIn("eng", result["audio_lang"])
        self.assertEqual(result["subtitle_url"], "")

    def test_dub_mode_rejects_episode_without_english_audio(self):
        page = self.EPISODE.replace("<span>English</span><span>Japanese</span>", "<span>Japanese</span>")
        def fetch(url, referer=None):
            if url == "https://anizone.to/anime/eu8bdgty":
                return self.SERIES
            if url == "https://anizone.to/anime/eu8bdgty/1":
                return page
            return ""
        self.extractor._download_webpage = Mock(side_effect=fetch)
        with self.assertRaisesRegex(RuntimeError, "audio inglés"):
            self.extractor.get_episode("anizone:eu8bdgty", "1", dub=True)

    def test_server_layer_exposes_varyg(self):
        self.extractor._download_webpage = Mock(side_effect=self._playback_fetch)
        servers = self.extractor.list_episode_servers("anizone:eu8bdgty", "1")
        self.assertEqual(len(servers), 1)
        self.assertEqual(servers[0].server_id, "varyg")
        self.assertTrue(servers[0].direct_url.endswith("master.m3u8"))


if __name__ == "__main__":
    unittest.main()
