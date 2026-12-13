"""yt-dlp as a library when the binary is absent (Android, no subprocess)."""

import sys
import types
import unittest
from unittest import mock

from extractors.base import BaseAnimeExtractor


def fake_yt_dlp(info, seen):
    module = types.ModuleType("yt_dlp")

    class YoutubeDL:
        def __init__(self, params):
            seen["params"] = params

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            seen["url"] = url
            seen["download"] = download
            return info

        def sanitize_info(self, value):
            return value

    module.YoutubeDL = YoutubeDL
    return module


class YtdlpLibraryFallbackTests(unittest.TestCase):
    def setUp(self):
        self.extractor = BaseAnimeExtractor()
        self.extractor._log = mock.Mock()

    def test_library_is_used_when_binary_is_missing(self):
        seen = {}
        info = {"url": "https://www.mp4upload.com/embed-x.html", "formats": [
            {"url": "https://a4.mp4upload.com:183/d/x/video.mp4", "ext": "mp4", "format_id": "0", "protocol": "https"},
        ]}
        with mock.patch("extractors.base.shutil.which", return_value=None), \
                mock.patch.dict(sys.modules, {"yt_dlp": fake_yt_dlp(info, seen)}):
            url = self.extractor._get_url_via_ytdlp("https://www.mp4upload.com/embed-x.html", referer="https://animeav1.com/x")
        self.assertEqual(url, "https://a4.mp4upload.com:183/d/x/video.mp4")
        self.assertFalse(seen["download"])
        self.assertEqual(seen["params"]["http_headers"]["Referer"], "https://animeav1.com/x")
        self.assertTrue(seen["params"]["quiet"])

    def test_library_errors_return_none(self):
        module = types.ModuleType("yt_dlp")

        class Broken:
            def __init__(self, params):
                raise RuntimeError("extractor broke")

        module.YoutubeDL = Broken
        with mock.patch("extractors.base.shutil.which", return_value=None), \
                mock.patch.dict(sys.modules, {"yt_dlp": module}):
            self.assertIsNone(self.extractor._get_url_via_ytdlp("https://x/embed"))

    def test_hanging_library_call_is_bounded_by_the_ytdlp_timeout(self):
        import time
        module = types.ModuleType("yt_dlp")

        class Hanging:
            def __init__(self, params):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def extract_info(self, url, download=True):
                time.sleep(5)
                return {"url": "https://late/video.mp4", "ext": "mp4"}

            def sanitize_info(self, value):
                return value

        module.YoutubeDL = Hanging
        self.extractor.ytdlp_timeout = 0.2
        started = time.monotonic()
        with mock.patch("extractors.base.shutil.which", return_value=None), \
                mock.patch.dict(sys.modules, {"yt_dlp": module}):
            result = self.extractor._get_url_via_ytdlp("https://x/embed")
        self.assertIsNone(result)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_without_binary_or_library_returns_none(self):
        with mock.patch("extractors.base.shutil.which", return_value=None), \
                mock.patch.dict(sys.modules, {"yt_dlp": None}):
            self.assertIsNone(self.extractor._get_url_via_ytdlp("https://x/embed"))


if __name__ == "__main__":
    unittest.main()
