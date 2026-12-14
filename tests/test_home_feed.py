import datetime
import unittest

from extractors.home_feed import (
    ANILIST_HOME_QUERY,
    anilist_variables,
    clean_title,
    parse_anilist_home,
    parse_animeav1_latest,
    parse_jkanime_latest,
)

# Shapes copied from the real front pages seen on 2026-12-13, plus hostile variants.
AV1 = '''<article class="group/item"><figure><img src="https://cdn.animeav1.com/thumbnails/4468.jpg" alt="backdrop"/>
<span>hace 4 horas</span></figure><div>Episodio <span>11</span></div>
<header><div class="text-2xs">Dark Summoner to Dekiteiru</div></header>
<a href="/media/dark-summoner-to-dekiteiru/11"><span class="sr-only">Ver</span></a></article>
<article class="group/item"><figure><img src="http://evil.test/x.jpg"/><span>hace 2 días</span></figure>
<header><div>Kanata <b>Kara</b></div></header><a href="/media/kanata-kara/10"></a></article>
<article class="group/item"><header><div>Bad</div></header><a href="/media/../etc/3"></a></article>'''

JK = '''<div class="card ml-2 mr-2"><a href="https://jkanime.net/kanata-kara/11/"><div class="d-thumb">
<img class="card-img-top" src="https://cdn.jkdesa.com/assets/images/animes/video/image/jkvideo_00b.jpg" alt="Kanata kara - 11">
<div class="badges badges-top"><span class="badge badge-primary">Ep 11</span><span class="badge"><i></i> Hoy</span></div></div>
<div class="card-body"><h5 class="strlimit card-title">Kanata kara</h5></div></a></div>'''


class LatestEpisodesTests(unittest.TestCase):
    def test_animeav1_latest_parses_valid_cards_and_drops_bad_ones(self):
        items = parse_animeav1_latest(AV1)
        self.assertEqual(items[0], {
            "id": "animeav1:https://animeav1.com/media/dark-summoner-to-dekiteiru",
            "title": "Dark Summoner to Dekiteiru", "episode": "11",
            "image": "https://cdn.animeav1.com/thumbnails/4468.jpg", "fresh": True,
        })
        self.assertEqual(items[1]["image"], "")
        self.assertEqual(items[1]["title"], "Kanata Kara")
        self.assertFalse(items[1]["fresh"])
        self.assertEqual(len(items), 2)

    def test_jkanime_latest(self):
        self.assertEqual(parse_jkanime_latest(JK), [{
            "id": "jkanime:https://jkanime.net/kanata-kara/",
            "title": "Kanata kara", "episode": "11",
            "image": "https://cdn.jkdesa.com/assets/images/animes/video/image/jkvideo_00b.jpg",
            "fresh": True,
        }])

    def test_latest_is_empty_on_unknown_markup(self):
        self.assertEqual(parse_animeav1_latest("<html>nuevo diseño</html>"), [])
        self.assertEqual(parse_jkanime_latest(""), [])
        self.assertEqual(parse_animeav1_latest(None), [])

    def test_latest_caps_at_12(self):
        card = "<article" + AV1.split("<article")[1]
        page = "".join(card.replace("dark-summoner-to-dekiteiru", f"s{i}") for i in range(20))
        self.assertEqual(len(parse_animeav1_latest(page)), 12)

    def test_latest_drops_duplicates(self):
        card = "<article" + AV1.split("<article")[1]
        self.assertEqual(len(parse_animeav1_latest(card * 3)), 1)

    def test_images_only_from_known_cover_hosts(self):
        page = AV1.replace("https://cdn.animeav1.com/thumbnails/4468.jpg", "https://192.168.1.1/x.jpg")
        self.assertEqual(parse_animeav1_latest(page)[0]["image"], "")
        payload = {"data": {"trending": {"media": [
            {"title": {"romaji": "A"}, "coverImage": {"large": "https://tracker.example/p.gif"}, "status": "FINISHED"},
            {"title": {"romaji": "B"}, "coverImage": {"large": "https://s4.anilist.co/file/b.jpg"}, "status": "FINISHED"},
        ]}}}
        self.assertEqual([t["image"] for t in parse_anilist_home(payload, 0)["trending"]],
                         ["", "https://s4.anilist.co/file/b.jpg"])

    def test_clean_title_strips_and_cuts(self):
        self.assertEqual(clean_title("  <i>A</i>\n  B "), "A B")
        self.assertEqual(clean_title("Tom &amp; Jerry"), "Tom & Jerry")
        self.assertEqual(len(clean_title("x" * 10_000)), 120)
        self.assertEqual(clean_title(None), "")
        self.assertEqual(clean_title(42), "")


class AniListHomeTests(unittest.TestCase):
    def test_anilist_home_parses_sections(self):
        now = 1_765_650_000
        payload = {"data": {
            "airing": {"media": [{
                "title": {"romaji": "Kyoufu Collector", "english": None},
                "coverImage": {"large": "https://s4.anilist.co/c.jpg"},
                "nextAiringEpisode": {"episode": 10, "airingAt": now + 86400 * 5},
            }]},
            "trending": {"media": [
                {"title": {"romaji": None, "english": "One Piece"},
                 "coverImage": {"large": "javascript:alert(1)"}, "status": "RELEASING"},
                {"title": {"romaji": "Dandadan"},
                 "coverImage": {"large": "https://s4.anilist.co/d.jpg"}, "status": "FINISHED"},
            ]},
            "upcoming": {"media": [
                {"title": {"romaji": "Cyborg 009: Nemesis"},
                 "coverImage": {"large": "https://s4.anilist.co/e.jpg"},
                 "startDate": {"year": 2026, "month": 1, "day": 9}},
                {"title": {"romaji": ""}, "startDate": {"year": 2026, "month": 1, "day": 9}},
            ]},
        }}
        feed = parse_anilist_home(payload, now)
        self.assertEqual(feed["airing"][0]["title"], "Kyoufu Collector")
        self.assertEqual(feed["airing"][0]["next_episode"], "10")
        self.assertIn(feed["airing"][0]["next_weekday"], ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"])
        self.assertEqual(feed["trending"][0], {"title": "One Piece", "image": "", "status": "en emisión"})
        self.assertEqual(feed["trending"][1]["status"], "terminado")
        self.assertEqual(feed["upcoming"], [{
            "title": "Cyborg 009: Nemesis", "image": "https://s4.anilist.co/e.jpg",
            "day": "09", "month": "ene",
        }])

    def test_anilist_home_tolerates_errors_payload(self):
        empty = {"airing": [], "trending": [], "upcoming": []}
        self.assertEqual(parse_anilist_home({"errors": [{"message": "x"}]}, 0), empty)
        self.assertEqual(parse_anilist_home(None, 0), empty)
        self.assertEqual(parse_anilist_home({"data": {"airing": {"media": [None, 3, {"title": "x"}]}}}, 0), empty)

    def test_airing_without_next_episode_has_empty_note_fields(self):
        payload = {"data": {"airing": {"media": [{"title": {"romaji": "A"}, "nextAiringEpisode": None}]}}}
        self.assertEqual(parse_anilist_home(payload, 0)["airing"],
                         [{"title": "A", "image": "", "next_episode": "", "next_weekday": ""}])

    def test_anilist_variables_and_query(self):
        self.assertEqual(anilist_variables(datetime.date(2026, 12, 13)), {"today": 20261213})
        self.assertIn("isAdult: false", ANILIST_HOME_QUERY)
        self.assertEqual(ANILIST_HOME_QUERY.count("isAdult: false"), 3)


if __name__ == "__main__":
    unittest.main()
