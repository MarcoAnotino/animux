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


    def test_a_title_inside_another_with_an_extra_word_is_another_work(self):
        # Seen 13-dic: "Re:Monster" scored 0.694 against "Monster" (another series).
        for requested, title in [
            ("Re:Monster", "Monster"),
            ("Monster", "Re:Monster"),
            ("Overlord", "Overlord II"),
            ("Spy x Family", "Spy x Family Season 2"),
            ("Boku no Hero Academia", "Boku no Hero Academia 7th Season"),
        ]:
            with self.subTest(requested=requested, title=title):
                self.assertLess(self.score(requested, title), THRESHOLD)

    def test_neutral_extra_words_still_match(self):
        for requested, title in [
            ("Spy x Family", "Spy x Family TV"),
            ("Spy x Family Season 1", "Spy x Family"),
            ("Shingeki no Kyojin", "Shingeki no Kyojin (2013)"),
            ("Re:Monster", "Re:Monster"),
            ("Re:Monster", "Remonster"),
            ("Kaiju No. 8", "Kaiju No 8"),
        ]:
            with self.subTest(requested=requested, title=title):
                self.assertGreaterEqual(self.score(requested, title), THRESHOLD)

    def test_an_alternate_title_can_still_match(self):
        # The best of the result's titles counts: a wrong main title does not hide a right alias.
        score = AnimeExtractor._match_score(
            "Re:Monster", {"title": "Monster", "alternate_titles": ["Re:Monster"]}
        )
        self.assertGreaterEqual(score, THRESHOLD)


if __name__ == "__main__":
    unittest.main()
