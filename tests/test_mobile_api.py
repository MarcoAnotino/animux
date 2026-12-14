import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "android" / "app" / "src" / "main" / "python"))
sys.path.insert(0, str(ROOT))

if "animux_library" not in sys.modules:
    _loader = importlib.machinery.SourceFileLoader("animux_library", str(ROOT / "animux-library"))
    _spec = importlib.util.spec_from_loader("animux_library", _loader)
    _module = importlib.util.module_from_spec(_spec)
    sys.modules["animux_library"] = _module
    _loader.exec_module(_module)

import mobile_api  # noqa: E402
from extractors import SourceCandidate  # noqa: E402
from extractors.base import ServerCandidate  # noqa: E402
try:
    from tests.test_home_feed import AV1, JK  # noqa: E402
except ImportError:  # run by `unittest discover -s tests`
    from test_home_feed import AV1, JK  # noqa: E402


class FakeExtractor:
    def __init__(self, error=None):
        self.error = error

    def _maybe_fail(self):
        if self.error:
            raise self.error

    def search(self, title, dub=False, lang="es"):
        self._maybe_fail()
        return [{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro", "extra": 1}]

    def list_episodes(self, title_or_id, dub=False, lang="es"):
        self._maybe_fail()
        return ["1", "2"]

    def get_episode(self, title_or_id, episode, dub=False, title=None, lang="es", **kwargs):
        self._maybe_fail()
        self.last_episode_call = (title_or_id, episode, title, kwargs)
        return {"url": "https://cdn.example/u.m3u8", "extractor": "miruro", **getattr(self, "extra_result", {})}

    def list_episode_sources(self, title_or_id, episode, lang="es", dub=False, title=None):
        return [
            SourceCandidate("miruro", "Miruro", "miruro:a", "T", str(episode), True, status="available"),
            SourceCandidate("anizone", "AniZone", "", "", str(episode), False,
                            status="unavailable", failure_reason="no matching title"),
        ]

    def list_episode_servers(self, title_or_id, episode, dub=False, title=None, lang="es"):
        return [ServerCandidate("miruro:kiwi", "miruro", "kiwi", "Kiwi", "", quality="1080p", status="available")]


class MobileApiTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(mobile_api, "_extractor", FakeExtractor())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mobile_api.proxy_stop)
        self.files = tempfile.TemporaryDirectory()
        self.addCleanup(self.files.cleanup)
        self.cache = pathlib.Path(self.files.name) / "cache"
        self.cache.mkdir()
        mobile_api.configure(self.files.name, str(self.cache))

    def test_search_returns_items_json(self):
        self.assertEqual(
            json.loads(mobile_api.search("t", "en", False)),
            {"ok": True, "items": [{"id": "miruro:a", "title": "T", "total_episodes": 3, "extractor": "miruro"}]},
        )

    def test_episodes_returns_numbers(self):
        self.assertEqual(json.loads(mobile_api.episodes("miruro:a", "en", False, "T")),
                         {"ok": True, "episodes": ["1", "2"]})

    def test_episode_fills_missing_keys(self):
        result = json.loads(mobile_api.episode("miruro:a", "1", "en", False, "T"))["result"]
        self.assertEqual(result["url"], "https://cdn.example/u.m3u8")
        self.assertEqual(result["origin"], "")
        self.assertEqual(result["subtitle_url"], "")
        self.assertEqual(result["audio_lang"], "")

    def test_errors_become_ok_false(self):
        with mock.patch.object(mobile_api, "_extractor", FakeExtractor(RuntimeError("boom"))):
            for raw in (
                mobile_api.search("t", "en", False),
                mobile_api.episodes("miruro:a", "en", False, "T"),
                mobile_api.episode("miruro:a", "1", "en", False, "T"),
            ):
                self.assertEqual(json.loads(raw), {"ok": False, "error": "boom"})

    def test_proxy_start_passes_headers_and_restarts(self):
        events = []

        class FakeProxy:
            def __init__(self, url, referer="", **kwargs):
                self.url = url
                events.append(("init", url, referer, kwargs.get("origin")))

            def start(self):
                events.append(("start", self.url))
                return "http://127.0.0.1:9/p/0.m3u8"

            def stop(self):
                events.append(("stop", self.url))

        with mock.patch.object(mobile_api, "HlsPrefetchProxy", FakeProxy):
            first = json.loads(mobile_api.proxy_start("https://cdn.example/u1", "r", "https://o"))
            mobile_api.proxy_start("https://cdn.example/u2", "", "")
            mobile_api.proxy_stop()
        self.assertEqual(first, {"ok": True, "url": "http://127.0.0.1:9/p/0.m3u8"})
        self.assertEqual(events, [
            ("init", "https://cdn.example/u1", "r", "https://o"), ("start", "https://cdn.example/u1"),
            ("stop", "https://cdn.example/u1"), ("init", "https://cdn.example/u2", "", ""),
            ("start", "https://cdn.example/u2"), ("stop", "https://cdn.example/u2"),
        ])

    def test_proxy_start_failure_is_reported(self):
        class Broken:
            def __init__(self, *a, **k):
                raise OSError("no port")

        with mock.patch.object(mobile_api, "HlsPrefetchProxy", Broken):
            self.assertEqual(json.loads(mobile_api.proxy_start("https://cdn.example/u.m3u8", "", "")),
                             {"ok": False, "error": "no port"})

    def test_proxy_stop_is_idempotent(self):
        self.assertEqual(json.loads(mobile_api.proxy_stop()), {"ok": True})
        self.assertEqual(json.loads(mobile_api.proxy_stop()), {"ok": True})


class SubtitleTests(unittest.TestCase):
    ASS = b"[Script Info]\n; English\nScriptType: v4.00+\n\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi\n"
    VTT = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n"
    SRT = b"1\n00:00:01,000 --> 00:00:02,000\nHi\n"

    def fetch(self, body, error=None):
        calls = []

        def fake(url, headers):
            calls.append((url, headers))
            if error:
                raise error
            return body

        return calls, mock.patch.object(mobile_api, "_fetch_bytes", fake)

    def run_subtitle(self, body, **kwargs):
        tmp = tempfile.mkdtemp()
        mobile_api.configure(tmp, tmp)
        calls, patcher = self.fetch(body, **kwargs)
        with patcher:
            reply = json.loads(mobile_api.subtitle("https://s/x.jpeg", "https://r/", "https://r"))
        return calls, reply

    def test_ass_labelled_vtt_is_detected_by_content(self):
        calls, reply = self.run_subtitle(self.ASS)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["mime"], "text/x-ssa")
        self.assertTrue(reply["path"].endswith(".ass"))
        self.assertEqual(pathlib.Path(reply["path"]).read_bytes(), self.ASS)
        self.assertEqual(calls[0][1]["Referer"], "https://r/")
        self.assertEqual(calls[0][1]["Origin"], "https://r")

    def test_vtt_and_srt_are_detected(self):
        self.assertEqual(self.run_subtitle(self.VTT)[1]["mime"], "text/vtt")
        self.assertEqual(self.run_subtitle(b"\xef\xbb\xbf" + self.VTT)[1]["mime"], "text/vtt")
        self.assertEqual(self.run_subtitle(self.SRT)[1]["mime"], "application/x-subrip")

    def test_no_origin_header_when_empty(self):
        mobile_api.configure(tempfile.mkdtemp(), tempfile.mkdtemp())
        calls, patcher = self.fetch(self.VTT)
        with patcher:
            mobile_api.subtitle("https://s/x.vtt", "", "")
        self.assertNotIn("Origin", calls[0][1])
        self.assertNotIn("Referer", calls[0][1])

    def test_unknown_content_and_download_errors_are_reported(self):
        self.assertFalse(self.run_subtitle(b"<html>403</html>")[1]["ok"])
        reply = self.run_subtitle(b"", error=OSError("HTTP 403"))[1]
        self.assertEqual(reply, {"ok": False, "error": "HTTP 403"})

    def test_subtitle_hashed_name_atomic_and_capped(self):
        import hashlib
        calls, reply = self.run_subtitle(self.VTT)
        name = pathlib.Path(reply["path"]).name
        self.assertEqual(name, "sub-" + hashlib.sha1(b"https://s/x.jpeg").hexdigest()[:12] + ".vtt")
        self.assertEqual([p.name for p in pathlib.Path(reply["path"]).parent.iterdir()], [name])
        big = b"WEBVTT\n" + b"x" * (6 * 1024 * 1024)
        self.assertFalse(self.run_subtitle(big)[1]["ok"])


class FacadeV1Tests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeExtractor()
        patcher = mock.patch.object(mobile_api, "_extractor", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.assertEqual(json.loads(mobile_api.configure(str(self.dir), str(self.dir))), {"ok": True})

    def call(self, fn, *args):
        reply = json.loads(getattr(mobile_api, fn)(*args))
        self.assertTrue(reply["ok"], reply)
        return reply

    def library_json(self):
        return json.loads((self.dir / "library.json").read_text())

    def progress(self, episode, position, duration, total=12, item="a"):
        return self.call("progress", item, "Title", "en", "sub", episode, position, duration, total)

    def test_none_arguments_are_empty_strings(self):
        mobile_api.episode(None, "1", "en", False, None)
        self.assertEqual(self.fake.last_episode_call[0], "")
        self.assertIsNone(self.fake.last_episode_call[2])

    def test_lazy_extractor_failure_is_json(self):
        with mock.patch.object(mobile_api, "_extractor", None), \
                mock.patch.object(mobile_api, "_make_extractor", side_effect=RuntimeError("init")):
            self.assertEqual(json.loads(mobile_api.search("t", "en", False)), {"ok": False, "error": "init"})

    def test_progress_creates_entry_resume_and_history(self):
        reply = self.progress("3", 100.0, 1400.0)
        entry = reply["entry"]
        self.assertFalse(reply["watched"])
        self.assertEqual(entry["status"], "watching")
        self.assertEqual(entry["total_episodes"], 12)
        self.assertEqual(entry["progress"], {"3": 100.0})
        self.assertEqual(entry["resume"]["episode"], "3")
        self.assertEqual(entry["resume"]["position_s"], 100.0)
        self.assertEqual(entry["resume"]["duration_s"], 1400.0)
        self.assertIn("updated_at", entry["resume"])
        self.assertEqual(self.library_json()["a"]["resume"]["episode"], "3")
        history = json.loads((self.dir / "history.json").read_text())
        self.assertEqual(set(history["a"]), {"id", "title", "episode", "mode", "language", "updated_at"})
        self.assertEqual(history["a"]["episode"], "3")

    def test_progress_90_percent_marks_watched_once_and_clears_partial(self):
        self.progress("3", 50.0, 1000.0)
        first = self.progress("3", 950.0, 1000.0)
        second = self.progress("3", 960.0, 1000.0)
        self.assertTrue(first["watched"] and second["watched"])
        entry = second["entry"]
        self.assertEqual(entry["watched_episodes"], ["3"])
        self.assertNotIn("3", entry["progress"])
        self.assertEqual(entry["last_episode"], "3")

    def test_progress_last_episode_completes_show(self):
        entry = self.progress("12", 990.0, 1000.0)["entry"]
        self.assertEqual(entry["status"], "completed")
        self.assertIsNotNone(entry["completed_at"])

    def test_progress_zero_duration_never_watches(self):
        reply = self.progress("1", 0.0, 0.0)
        self.assertFalse(reply["watched"])
        self.assertEqual(reply["entry"]["watched_episodes"], [])

    def test_decimal_episode_progress(self):
        self.progress("12", 990.0, 1000.0, total=None)
        entry = self.progress("12.5", 995.0, 1000.0, total=None)["entry"]
        self.assertEqual(entry["watched_episodes"], ["12", "12.5"])

    def test_string_total_from_the_app_matches_the_desktop(self):
        # The app sends the desktop's total verbatim as text: "13" for [1..12, 12.5, 13].
        self.progress("12.5", 10.0, 1000.0, total="5")
        entry = self.progress("13", 990.0, 1000.0, total="13")["entry"]
        self.assertEqual(entry["total_episodes"], 13)
        self.assertEqual(entry["status"], "completed")
        self.assertEqual(self.call("library_upsert", "b", "B", "en", "sub", "12.5")["entry"]["total_episodes"], 12.5)

    def test_unknown_keys_survive_writes(self):
        self.call("library_upsert", "a", "Title", "en", "sub", 12)
        data = self.library_json()
        data["a"]["custom"] = 1
        (self.dir / "library.json").write_text(json.dumps(data))
        self.call("library_status", "a", "dropped")
        self.assertEqual(self.library_json()["a"]["custom"], 1)
        self.assertEqual(self.library_json()["a"]["status"], "dropped")

    def test_library_views_and_favorites(self):
        self.call("library_upsert", "a", "Bravo", "en", "sub", 12)
        self.call("library_upsert", "b", "Alpha", "en", "dub", 0)
        self.call("library_status", "b", "completed")
        self.assertTrue(self.call("library_favorite", "a", True)["entry"]["favorite"])
        titles = lambda view: [e["title"] for e in self.call("library", view)["entries"]]
        self.assertEqual(titles("all"), ["Alpha", "Bravo"])
        self.assertEqual(titles("watching"), ["Bravo"])
        self.assertEqual(titles("completed"), ["Alpha"])
        self.assertEqual(titles("favorites"), ["Bravo"])
        self.assertEqual(self.call("library_remove", "a"), {"ok": True})
        self.assertEqual(titles("all"), ["Alpha"])
        self.assertFalse(json.loads(mobile_api.library_status("zzz", "dropped"))["ok"])

    def test_history_newest_first_and_limit(self):
        for item in ("a", "b", "c"):
            self.progress("1", 10.0, 1000.0, item=item)
        history = json.loads((self.dir / "history.json").read_text())
        history["a"]["updated_at"] = "2030-01-01T00:00:00Z"
        history["b"]["updated_at"] = "2029-01-01T00:00:00Z"
        history["c"]["updated_at"] = "2028-01-01T00:00:00Z"
        (self.dir / "history.json").write_text(json.dumps(history))
        self.assertEqual([i["id"] for i in self.call("history", 10)["items"]], ["a", "b", "c"])
        self.assertEqual([i["id"] for i in self.call("history", 2)["items"]], ["a", "b"])

    def test_details_parses_anilist(self):
        payload = {"data": {"Media": {
            "coverImage": {"large": "https://img/c.jpg"},
            "description": "<i>Hello</i><br>world " + "x" * 700,
            "episodes": 28,
        }}}
        with mock.patch.object(mobile_api, "_post_json", return_value=payload) as post:
            reply = self.call("details", "Frieren")
        self.assertEqual(post.call_args[0][0], "https://graphql.anilist.co")
        self.assertEqual(post.call_args[0][1]["variables"], {"search": "Frieren"})
        self.assertEqual(reply["cover_url"], "https://img/c.jpg")
        self.assertEqual(reply["total_episodes"], 28)
        self.assertTrue(reply["synopsis"].startswith("Hello"))
        self.assertNotIn("<", reply["synopsis"])
        self.assertLessEqual(len(reply["synopsis"]), 600)

    def test_sources_and_servers_shape(self):
        sources = self.call("sources", "miruro:a", "1", "en", False, "T")["sources"]
        self.assertEqual(sources[0], {"source_id": "miruro", "label": "Miruro",
                                      "status": "available", "detail": ""})
        self.assertEqual(sources[1]["detail"], "no matching title")
        servers = self.call("servers", "miruro:a", "1", "en", False, "T", "auto")["servers"]
        self.assertEqual(servers, [{"candidate_id": "miruro:kiwi", "label": "Kiwi",
                                    "quality": "1080p", "status": "available"}])
        self.assertTrue(self.call("servers", "miruro:a", "1", "en", False, "T", "miruro")["servers"])
        self.assertFalse(json.loads(mobile_api.servers("miruro:a", "1", "en", False, "T", "anizone"))["ok"])

    def test_episode_includes_cdn_fields(self):
        self.fake.extra_result = {"cdn_bytes_per_second": 900000.0, "cdn_ratio": 3.0,
                                  "source": "miruro", "server_label": "Kiwi"}
        result = self.call("episode", "miruro:a", "1", "en", False, "T", "miruro", "miruro:kiwi")["result"]
        self.assertEqual(result["cdn_bytes_per_second"], 900000.0)
        self.assertEqual(result["cdn_ratio"], 3.0)
        self.assertEqual(result["source"], "miruro")
        self.assertEqual(result["server_label"], "Kiwi")
        self.assertEqual(self.fake.last_episode_call[3], {"source": "miruro", "server": "miruro:kiwi"})
        self.fake.extra_result = {}
        plain = self.call("episode", "miruro:a", "1", "en", False, "T")["result"]
        self.assertEqual(plain["cdn_ratio"], 0)


if __name__ == "__main__":
    unittest.main()


class BackupTests(unittest.TestCase):
    """Library backup: export both files, import only after full validation."""

    setUp = FacadeV1Tests.setUp
    call = FacadeV1Tests.call
    progress = FacadeV1Tests.progress

    def export(self):
        return json.loads(self.call("backup_export")["text"])

    def test_export_contains_library_and_history(self):
        self.progress("3", 100.0, 1400.0)
        backup = self.export()
        self.assertEqual(backup["format"], "animux-backup")
        self.assertEqual(backup["version"], 1)
        self.assertIn("a", backup["library"])
        self.assertIn("a", backup["history"])

    def test_import_round_trip_replaces_both_files(self):
        self.progress("3", 100.0, 1400.0)
        text = self.call("backup_export")["text"]
        self.call("library_remove", "a")
        reply = self.call("backup_import", text)
        self.assertEqual((reply["library"], reply["history"]), (1, 1))
        ids = [item["id"] for item in self.call("library", "all")["entries"]]
        self.assertEqual(ids, ["a"])
        for name in ("library.json", "history.json"):
            self.assertEqual((self.dir / name).stat().st_mode & 0o777, 0o600, name)

    def test_import_rejects_bad_input_without_touching_files(self):
        self.progress("3", 100.0, 1400.0)
        before = {name: (self.dir / name).read_bytes() for name in ("library.json", "history.json")}
        good = {"format": "animux-backup", "version": 1, "library": {}, "history": {}}
        cases = {
            "not json": "not json",
            "wrong format": json.dumps({**good, "format": "x"}),
            "wrong version": json.dumps({**good, "version": 2}),
            "library list": json.dumps({**good, "library": []}),
            "history list": json.dumps({**good, "history": []}),
            "entry not object": json.dumps({**good, "library": {"a": "x"}}),
            "too big": json.dumps(good) + " " * (5 * 1024 * 1024),
        }
        for label, text in cases.items():
            with self.subTest(label):
                reply = json.loads(mobile_api.backup_import(text))
                self.assertFalse(reply["ok"], reply)
                after = {name: (self.dir / name).read_bytes() for name in before}
                self.assertEqual(after, before)


class HomeFeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        mobile_api.configure(str(self.dir), str(self.dir))

    def call(self, *args):
        return json.loads(mobile_api.home_feed(*args))

    def test_home_feed_fetches_and_caches(self):
        feed = {"latest": [{"id": "animeav1:https://animeav1.com/media/a", "title": "A",
                            "episode": "1", "image": "", "fresh": True}],
                "airing": [], "trending": [], "upcoming": []}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed) as fetch:
            first = self.call("es", False)
            second = self.call("es", False)
        self.assertEqual(fetch.call_count, 1)
        self.assertTrue(first["ok"])
        self.assertEqual(first["latest"][0]["title"], "A")
        self.assertFalse(second["stale"])
        self.assertEqual(second["latest"], first["latest"])

    def test_home_feed_refetches_after_30_min_and_serves_stale_when_offline(self):
        feed = {"latest": [], "airing": [{"title": "K", "image": "", "next_episode": "2",
                                          "next_weekday": "jue"}], "trending": [], "upcoming": []}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed):
            self.call("es", True)
        old = time.time() - 3600
        os.utime(mobile_api._home_cache_path("es", True), (old, old))
        with mock.patch.object(mobile_api, "_fetch_home", side_effect=OSError("offline")) as fetch:
            reply = self.call("es", True)
        fetch.assert_called_once()
        self.assertTrue(reply["ok"])
        self.assertTrue(reply["stale"])
        self.assertEqual(reply["airing"][0]["title"], "K")

    def test_allow_stale_answers_from_an_old_cache_without_the_network(self):
        # Inicio shows the saved lists at once (behind the splash) and refreshes afterwards.
        feed = {"latest": [], "airing": [{"title": "K", "image": "", "next_episode": "2",
                                          "next_weekday": "jue"}], "trending": [], "upcoming": []}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed):
            self.call("es", False)
        old = time.time() - 3600
        os.utime(mobile_api._home_cache_path("es", False), (old, old))
        with mock.patch.object(mobile_api, "_fetch_home") as fetch:
            reply = self.call("es", False, True)
        fetch.assert_not_called()
        self.assertTrue(reply["stale"])
        self.assertEqual(reply["airing"][0]["title"], "K")

    def test_allow_stale_still_fetches_when_there_is_no_cache(self):
        feed = {"latest": [], "airing": [], "trending": [], "upcoming": []}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed) as fetch:
            reply = self.call("es", False, True)
        fetch.assert_called_once()
        self.assertFalse(reply["stale"])

    def test_allow_stale_ignores_a_cache_older_than_a_day(self):
        feed = {"latest": [], "airing": [], "trending": [], "upcoming": []}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed):
            self.call("es", False)
        old = time.time() - 2 * 86400
        os.utime(mobile_api._home_cache_path("es", False), (old, old))
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed) as fetch:
            self.call("es", False, True)
        fetch.assert_called_once()

    def test_home_feed_offline_without_cache_is_empty_not_error(self):
        with mock.patch.object(mobile_api, "_fetch_home", side_effect=OSError("offline")):
            reply = self.call("en", False)
        self.assertTrue(reply["ok"])
        self.assertEqual((reply["latest"], reply["airing"], reply["trending"], reply["upcoming"]),
                         ([], [], [], []))

    def test_home_feed_cache_older_than_a_day_is_ignored(self):
        feed = {"latest": [], "airing": [], "upcoming": [],
                "trending": [{"title": "T", "image": "", "status": "terminado"}]}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed):
            self.call("en", True)
        old = time.time() - 2 * 86400
        os.utime(mobile_api._home_cache_path("en", True), (old, old))
        with mock.patch.object(mobile_api, "_fetch_home", side_effect=OSError("offline")):
            reply = self.call("en", True)
        self.assertEqual(reply["trending"], [])

    def test_home_feed_corrupt_cache_is_ignored(self):
        mobile_api._home_cache_path("es", False).write_text("{no json")
        with mock.patch.object(mobile_api, "_fetch_home", side_effect=OSError("offline")):
            reply = self.call("es", False)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["latest"], [])

    def test_home_feed_rejects_unknown_language(self):
        self.assertFalse(self.call("fr", False)["ok"])

    def test_fetch_home_latest_only_for_sub_es_and_sections_fail_alone(self):
        with mock.patch.object(mobile_api, "_post_json", side_effect=OSError("429")), \
                mock.patch.object(mobile_api, "_get_text", return_value=JK):
            feed = mobile_api._fetch_home("es", False)
        self.assertEqual(len(feed["latest"]), 1)
        self.assertEqual(feed["airing"], [])
        with mock.patch.object(mobile_api, "_post_json", return_value={"data": {}}), \
                mock.patch.object(mobile_api, "_get_text") as get:
            mobile_api._fetch_home("es", True)
            mobile_api._fetch_home("en", False)
        get.assert_not_called()

    def test_fetch_home_prefers_jkanime(self):
        # JKAnime streams HLS fetched in parallel; AnimeAV1's mp4upload gave ~2 Mbps on one connection.
        pages = {"https://animeav1.com/": AV1, "https://jkanime.net/": JK}
        with mock.patch.object(mobile_api, "_post_json", return_value={"data": {}}), \
                mock.patch.object(mobile_api, "_get_text", side_effect=lambda u, **kw: pages[u]) as get:
            feed = mobile_api._fetch_home("es", False)
        self.assertTrue(feed["latest"][0]["id"].startswith("jkanime:"))
        self.assertEqual([c.args[0] for c in get.call_args_list], ["https://jkanime.net/"])

    def test_fetch_home_falls_back_to_animeav1(self):
        pages = {"https://jkanime.net/": "<html></html>", "https://animeav1.com/": AV1}
        with mock.patch.object(mobile_api, "_post_json", return_value={"data": {}}), \
                mock.patch.object(mobile_api, "_get_text", side_effect=lambda u, **kw: pages[u]):
            feed = mobile_api._fetch_home("es", False)
        self.assertTrue(feed["latest"][0]["id"].startswith("animeav1:"))

    def test_fetch_home_raises_when_everything_failed(self):
        with mock.patch.object(mobile_api, "_post_json", side_effect=OSError("down")), \
                mock.patch.object(mobile_api, "_get_text", side_effect=OSError("down")):
            with self.assertRaises(OSError):
                mobile_api._fetch_home("es", False)

    def test_home_feed_still_answers_when_cache_cannot_be_written(self):
        feed = {"latest": [], "airing": [], "upcoming": [],
                "trending": [{"title": "T", "image": "", "status": "terminado"}]}
        with mock.patch.object(mobile_api, "_fetch_home", return_value=feed), \
                mock.patch.object(pathlib.Path, "write_text", side_effect=OSError("disk full")):
            reply = self.call("en", False)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(reply["trending"][0]["title"], "T")

    def test_fetch_home_skips_the_fallback_page_when_the_budget_is_spent(self):
        clock = iter([0.0, 19.0, 19.0, 19.0])
        with mock.patch.object(mobile_api.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.object(mobile_api, "_post_json", return_value={"data": {}}), \
                mock.patch.object(mobile_api, "_get_text", return_value="<html></html>") as get:
            mobile_api._fetch_home("es", False)
        self.assertEqual([c.args[0] for c in get.call_args_list], ["https://jkanime.net/"])

    def test_fetch_home_gives_each_request_only_the_remaining_budget(self):
        clock = iter([0.0, 12.0, 12.0, 12.0])
        with mock.patch.object(mobile_api.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.object(mobile_api, "_post_json", return_value={"data": {}}) as post, \
                mock.patch.object(mobile_api, "_get_text", return_value=JK) as get:
            mobile_api._fetch_home("es", False)
        self.assertEqual(post.call_args.kwargs["timeout"], 10)
        self.assertLessEqual(get.call_args.kwargs["timeout"], 8)
