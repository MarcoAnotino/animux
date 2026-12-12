import os
import pathlib
import subprocess
import unittest
from unittest.mock import patch

from extractors.anizone import AniZoneExtractor

ROOT = pathlib.Path(__file__).resolve().parents[1]


class AniZoneAliasHotfixTests(unittest.TestCase):
    def test_extracts_romaji_and_synonyms_from_anidb_detail(self):
        page = '''
        <html><body>
          <h1>Solo Leveling</h1>
          <a>Trailer</a><button>Share</button>
          <div>Ore dake Level Up na Ken</div>
          <div>Winter 2024</div><div>23m</div>
          <h3>Synonyms</h3>
          <div>Na Honjaman Level Up, I Level Up Alone</div>
          <h3>Relations</h3>
        </body></html>
        '''
        aliases = AniZoneExtractor._aliases_from_anidb_detail(page, "Solo Leveling")
        self.assertIn("Ore dake Level Up na Ken", aliases)
        self.assertIn("Na Honjaman Level Up", aliases)
        self.assertIn("I Level Up Alone", aliases)

    def test_search_retries_with_anidb_alias_and_ranks_english_title(self):
        ex = AniZoneExtractor()
        result = {
            "id": "anizone:eu8bdgty",
            "title": "Solo Leveling",
            "total_episodes": 12,
            "extractor": "anizone",
            "url": "https://anizone.to/anime/eu8bdgty",
        }
        def site(query):
            if query == "Ore dake Level Up na Ken":
                return [result]
            return []
        with patch.object(ex, "_search_site_candidates", side_effect=site), \
             patch.object(ex, "_anidb_alias_queries", return_value=["Ore dake Level Up na Ken"]):
            rows = ex.search("Solo Leveling")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "anizone:eu8bdgty")
        self.assertEqual(rows[0]["title"], "Solo Leveling")

    def test_shell_forwards_anizone_debug_lines(self):
        text = (ROOT / "animux").read_text(encoding="utf-8")
        self.assertIn('ANIMUX_ANIZONE_DEBUG:-0', text)
        self.assertIn("grep -E '^\\[anizone\\]\\[debug\\]'", text)


if __name__ == "__main__":
    unittest.main()
