"""How titles from one site are matched to another site's search results."""

import unittest

from extractors import AnimeExtractor

THRESHOLD = 0.58  # _best_episode_match's minimum


class TitleMatchTests(unittest.TestCase):
    def score(self, requested, title, **facts):
        return AnimeExtractor._match_score(requested, {"title": title, **facts})

    def test_same_name_written_without_spaces_matches(self):
        # AnimeAV1 lists "Re:Monster" as "Remonster" (13-dic): it scored 0.568 and was skipped.
        self.assertGreaterEqual(self.score("Re:Monster", "Remonster"), THRESHOLD)
        self.assertGreaterEqual(self.score("Kaiju No. 8", "Kaiju No 8"), THRESHOLD)

    def test_spacing_does_not_override_a_different_season(self):
        self.assertLess(self.score("Re:Monster", "Remonster Season 2"), THRESHOLD)
        self.assertEqual(self.score("Re:Monster Season 2", "Remonster", season=1), 0.0)

    def test_different_titles_still_do_not_match(self):
        self.assertLess(self.score("Re:Monster", "Re:Zero kara Hajimeru Isekai Seikatsu"), THRESHOLD)
        self.assertLess(self.score("Re:Monster", "Remonsters"), THRESHOLD + 0.35)  # not forced to 1


if __name__ == "__main__":
    unittest.main()
