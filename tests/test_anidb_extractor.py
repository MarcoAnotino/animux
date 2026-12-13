import unittest
from unittest.mock import Mock, patch

from extractor import AnimeExtractor
from extractors.anidb import AniDBExtractor


class TestAniDBExtractor(unittest.TestCase):
    BROWSE_HTML = '''
    <div class="anime-grid">
      <a href="/anime/solo-leveling-4883" class="anime-card block group" title="Solo Leveling">
        <div><img src="https://cdn.xlsbox.com/poster/small/x/4883.jpg" alt="Solo Leveling" loading="lazy"></div>
        <p>Solo Leveling</p>
      </a>
      <a href="https://anidb.app/anime/solo-leveling-season-2-arise-from-the-shadow-4884"
         class="anime-card block group" title="Solo Leveling Season 2: Arise from the Shadow">
        <img src="https://cdn.xlsbox.com/poster/small/x/4884.jpg" alt="Solo Leveling Season 2: Arise from the Shadow">
      </a>
    </div>
    '''


    SUGGEST_HTML = '''
    <a data-search-item href="/anime/solo-leveling-4883" title="Solo Leveling">
      <img src="https://cdn.xlsbox.com/poster/small/x/4883.jpg" alt="Solo Leveling">
      <span>Solo Leveling</span>
    </a>
    <a data-search-item href="/anime/solo-leveling-season-2-arise-from-the-shadow-4884"
       title="Solo Leveling Season 2: Arise from the Shadow">
      <span>Solo Leveling Season 2: Arise from the Shadow</span>
    </a>
    '''
    OTOME_HTML = '''
    <a href="/anime/trapped-in-a-dating-sim-the-world-of-otome-games-is-tough-for-mobs-4444"
       class="anime-card block group"
       title="Trapped in a Dating Sim: The World of Otome Games Is Tough for Mobs">
      <img src="https://cdn.xlsbox.com/poster/small/x/4444.jpg"
           alt="Trapped in a Dating Sim: The World of Otome Games Is Tough for Mobs">
    </a>
    '''

    def setUp(self):
        self.extractor = AniDBExtractor()
        self.extractor._log = Mock()

    def test_browse_parser_handles_void_img_and_keeps_cover(self):
        results = self.extractor._parse_browse(self.BROWSE_HTML)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["id"], "anidb:solo-leveling-4883")
        self.assertEqual(results[0]["title"], "Solo Leveling")
        self.assertEqual(
            results[0]["cover_url"],
            "https://cdn.xlsbox.com/poster/small/x/4883.jpg",
        )

    def test_server_side_alternate_title_match_is_not_discarded(self):
        # Searching "otome game" can return an English localized title whose
        # visible words do not contain the original query. AniDB already did the
        # matching, so the extractor must trust the returned card.
        with patch.object(self.extractor, "_http_get", return_value=self.OTOME_HTML), \
             patch.object(self.extractor, "_episode_records", return_value=[]):
            results = self.extractor.search("otome game")
        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["id"],
            "anidb:trapped-in-a-dating-sim-the-world-of-otome-games-is-tough-for-mobs-4444",
        )

    def test_search_prefers_live_suggestions_html_and_enriches_episode_counts(self):
        calls = []

        def http(url, referer=None):
            calls.append(url)
            if '/search/suggestions?' in url:
                return self.SUGGEST_HTML
            raise AssertionError(f'unexpected URL: {url}')

        def records(identifier):
            if str(identifier).endswith('4883'):
                return [{"id": str(i), "number": str(i)} for i in range(1, 13)]
            return [{"id": str(i), "number": str(i)} for i in range(1, 14)]

        with patch.object(self.extractor, '_http_get', side_effect=http), \
             patch.object(self.extractor, '_episode_records', side_effect=records):
            results = self.extractor.search('solo leveling')

        self.assertEqual([row['id'] for row in results], [
            'anidb:solo-leveling-4883',
            'anidb:solo-leveling-season-2-arise-from-the-shadow-4884',
        ])
        self.assertEqual(len(calls), 1)
        self.assertEqual([row['total_episodes'] for row in results], [12, 13])

    def test_search_tries_browse_if_suggestions_are_blocked(self):
        def http(url, referer=None):
            if '/search/suggestions?' in url:
                raise RuntimeError('AniDB fue bloqueado por Cloudflare (curl-cffi/chrome).')
            if '/browse?' in url:
                return self.BROWSE_HTML
            raise AssertionError(f'unexpected URL: {url}')

        with patch.object(self.extractor, '_http_get', side_effect=http):
            results = self.extractor.search('solo leveling')

        self.assertEqual(results[0]['id'], 'anidb:solo-leveling-4883')

    def test_search_tries_suggestions_if_full_browse_would_be_blocked(self):
        # Regression: the old implementation loaded /browse first and raised
        # immediately on Cloudflare, so the site's own suggestions endpoint was
        # never reached.  Suggestions are now the primary search route.
        with patch.object(self.extractor, '_http_get', return_value=self.SUGGEST_HTML) as http:
            results = self.extractor.search('solo leveling')
        self.assertTrue(results)
        self.assertTrue(any('/search/suggestions?' in call.args[0] for call in http.call_args_list))

    def test_episode_api_accepts_current_object_wrapper_and_number_ranges(self):
        payload = '''{"episodes":[
          {"id":991,"number":1,"number2":0,"filler":false},
          {"id":992,"number":2,"number2":3,"filler":false}
        ]}'''
        with patch.object(self.extractor, "_http_get", return_value=payload):
            episodes = self.extractor.list_episodes("anidb:solo-leveling-4883")
            mapping = self.extractor._episode_map("anidb:solo-leveling-4883")
        self.assertEqual(episodes, ["1", "2", "3"])
        self.assertEqual(mapping["1"], "991")
        self.assertEqual(mapping["2"], "992")
        self.assertEqual(mapping["3"], "992")

    def test_current_sub_and_dub_codes_select_correct_embed(self):
        languages = '''{"languages":[
          {"code":"sub","embed_url":"https://embed.example/sub"},
          {"code":"dub","embed_url":"https://embed.example/dub"}
        ]}'''
        with patch.object(self.extractor, "_http_get", return_value=languages):
            sub = self.extractor._language_for_mode("991", dub=False)
            dub = self.extractor._language_for_mode("991", dub=True)
        self.assertEqual(sub["embed_url"], "https://embed.example/sub")
        self.assertEqual(dub["embed_url"], "https://embed.example/dub")

    def test_legacy_jpn_eng_codes_remain_supported(self):
        languages = '''[
          {"language":"jpn","embed_url":"https://embed.example/sub"},
          {"language":"eng","embed_url":"https://embed.example/dub"}
        ]'''
        with patch.object(self.extractor, "_http_get", return_value=languages):
            self.assertEqual(
                self.extractor._language_for_mode("991", dub=False)["embed_url"],
                "https://embed.example/sub",
            )
            self.extractor._languages_cache.clear()
            self.assertEqual(
                self.extractor._language_for_mode("991", dub=True)["embed_url"],
                "https://embed.example/dub",
            )

    def test_sub_and_dub_resolve_relative_hls_to_real_media(self):
        episodes = '{"episodes":[{"id":991,"number":1}]}'
        languages = '''{"languages":[
          {"code":"sub","embed_url":"https://embed.example/player/sub/index.html"},
          {"code":"dub","embed_url":"https://embed.example/player/dub/index.html"}
        ]}'''
        master = '''#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=1280x720
720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1800000,RESOLUTION=1920x1080
1080/index.m3u8
'''

        def http(url, referer=None):
            if url.endswith('/api/frontend/anime/4883/episodes'):
                return episodes
            if url.endswith('/api/frontend/episode/991/languages'):
                return languages
            if url == 'https://embed.example/player/sub/index.html':
                return "const cfg={file:'../../media/sub/master.m3u8'};"
            if url == 'https://embed.example/player/dub/index.html':
                return "const cfg={file:'../../media/dub/master.m3u8'};"
            if url in {
                'https://embed.example/media/sub/master.m3u8',
                'https://embed.example/media/dub/master.m3u8',
            }:
                return master
            raise AssertionError(f'unexpected URL: {url}')

        with patch.object(self.extractor, '_http_get', side_effect=http):
            sub = self.extractor.get_episode('anidb:solo-leveling-4883', '1', dub=False)
            self.extractor._languages_cache.clear()
            dub = self.extractor.get_episode('anidb:solo-leveling-4883', '1', dub=True)

        self.assertEqual(
            sub['url'], 'https://embed.example/media/sub/1080/index.m3u8'
        )
        self.assertEqual(
            dub['url'], 'https://embed.example/media/dub/1080/index.m3u8'
        )
        self.assertEqual(sub['protocol'], 'm3u8_native')
        self.assertEqual(dub['protocol'], 'm3u8_native')

    def test_curl_cffi_cli_uses_current_header_parameter_syntax(self):
        calls = []
        def run(command):
            calls.append(command)
            return '{"episodes":[]}'
        with patch.object(self.extractor, '_browser_curl', return_value=''), \
             patch.object(self.extractor, '_curl_cffi_cli', return_value='/opt/homebrew/bin/curl-cffi'), \
             patch.object(self.extractor, '_subprocess_text', side_effect=run):
            body = self.extractor._http_get(
                'https://anidb.app/api/frontend/anime/4883/episodes',
                referer='https://anidb.app/anime/solo-leveling-4883',
            )
        self.assertEqual(body, '{"episodes":[]}')
        command = calls[0]
        self.assertEqual(command[:2], ['/opt/homebrew/bin/curl-cffi', 'get'])
        # The URL follows "--" so it can never be read as an option (SEC-03).
        self.assertEqual(
            command[command.index('--') + 1],
            'https://anidb.app/api/frontend/anime/4883/episodes',
        )
        self.assertIn('--body', command)
        self.assertIn('--impersonate', command)
        self.assertIn('Referer:https://anidb.app/anime/solo-leveling-4883', command)
        self.assertNotIn('-H', command)

    def test_cloudflare_markers_are_detected(self):
        for body in (
            '<title>Just a moment...</title>',
            '<script src="/cdn-cgi/challenge-platform/x.js"></script>',
            '{"error":"NEED_CAPTCHA"}',
        ):
            self.assertTrue(self.extractor._cloudflare_blocked(body))
        self.assertFalse(self.extractor._cloudflare_blocked('{"episodes":[]}'))


class TestAniDBOrchestration(unittest.TestCase):
    def test_english_skips_retired_anidb_then_miruro_anizone_gogo(self):
        calls = []

        class FakeMiruro:
            site_name = 'miruro'
            supports_dub = True
            _VALID_URL = r'$^'
            def search(self, title, dub=False):
                calls.append('miruro')
                return []

        class FakeAniDB:
            site_name = 'anidb'
            supports_dub = True
            _VALID_URL = r'$^'
            def search(self, title, dub=False):
                calls.append('anidb')
                return []

        class FakeAniZone:
            site_name = 'anizone'
            supports_dub = True
            _VALID_URL = r'$^'
            def search(self, title, dub=False):
                calls.append('anizone')
                return []

        class FakeGogo:
            site_name = 'gogoanime'
            supports_dub = True
            _VALID_URL = r'$^'
            def search(self, title, dub=False):
                calls.append('gogoanime')
                return [{
                    'id': 'gogoanime:id', 'title': title,
                    'total_episodes': 1, 'extractor': 'gogoanime'
                }]

        results = AnimeExtractor((FakeGogo, FakeAniDB, FakeAniZone, FakeMiruro)).search(
            'Solo Leveling', lang='en'
        )
        self.assertEqual(calls, ['miruro', 'anizone', 'gogoanime'])
        self.assertEqual(results[0]['extractor'], 'gogoanime')


if __name__ == '__main__':
    unittest.main()
