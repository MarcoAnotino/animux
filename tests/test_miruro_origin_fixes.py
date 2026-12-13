"""Regression tests for the final review of the Miruro source."""

import io
import pathlib
import tempfile
import unittest
import urllib.error
from unittest import mock

from extractors import streaming
from extractors.miruro import MiruroExtractor
from extractors.miruro_parse import normalize_origin
from extractors.streaming import ProbeResult, choose_stable_stream, probe_stream
from tests.test_shell_streaming_and_bridge import ShellHarness


class _Opener:
    def __init__(self, error=None, body=b""):
        self.error = error
        self.body = body

    def open(self, request, timeout=None):
        if self.error:
            raise self.error
        return io.BytesIO(self.body)


class MiruroPageErrorTests(unittest.TestCase):
    def setUp(self):
        self.extractor = MiruroExtractor()
        self.extractor._log = mock.Mock()

    def test_cloudflare_403_response_raises_clear_error(self):
        body = io.BytesIO(b"<html><title>Just a moment...</title></html>")
        error = urllib.error.HTTPError("https://miruro.cx/search?q=x", 403, "Forbidden", {}, body)
        self.extractor.opener = _Opener(error=error)
        with self.assertRaises(RuntimeError) as ctx:
            self.extractor.search("frieren")
        self.assertIn("Cloudflare", str(ctx.exception))

    def test_network_failure_raises_connection_error_not_missing_subtitles(self):
        self.extractor.opener = _Opener(error=urllib.error.URLError("timed out"))
        with self.assertRaises(RuntimeError) as ctx:
            self.extractor.get_episode("miruro:abc", "1")
        self.assertIn("no respondió", str(ctx.exception))
        self.assertNotIn("subtítulos", str(ctx.exception))


class OriginValidationTests(unittest.TestCase):
    def test_origin_with_spaces_commas_or_globs_is_rejected(self):
        for value in (
            "https://a.cc --stream-record=x.ts",
            "https://a.cc,X-Evil:1",
            "https://*.cc",
            "https://a.cc\n--script=x",
            "javascript://a.cc",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_origin(value), "")

    def test_valid_origins_with_port_are_kept(self):
        self.assertEqual(normalize_origin("https://cdn-1.example.com:8443/x"), "https://cdn-1.example.com:8443")
        self.assertEqual(normalize_origin("http://a.cc"), "http://a.cc")


class StableProbeOriginTests(unittest.TestCase):
    def test_choose_stable_stream_passes_candidate_origin_to_probe(self):
        seen = []

        def probe(candidate_id, url, referer, **kwargs):
            seen.append(kwargs.get("origin"))
            return ProbeResult(candidate_id, True, latency=0.1, bytes_read=1,
                               bytes_per_second=1, status="ok")

        choose_stable_stream(
            [{"candidate_id": "miruro:a", "url": "https://a/m.m3u8", "origin": "https://o.example"},
             {"candidate_id": "miruro:b", "url": "https://b/m.m3u8"}],
            probe=probe,
        )
        self.assertEqual(sorted(seen, key=str), ["", "https://o.example"])

    def test_probe_stream_forwards_origin_to_hls_probe(self):
        fake = mock.Mock(return_value=streaming.HlsThroughput(False, 0, 0, 0, 0))
        with mock.patch.object(streaming, "probe_hls_throughput", fake):
            probe_stream("miruro:a", "https://a/m.m3u8", "https://r/", origin="https://o.example")
        self.assertEqual(fake.call_args.kwargs.get("origin"), "https://o.example")


class OriginShellTests(ShellHarness):
    def test_snapshot_and_restore_keep_provider_origin(self):
        out = self.run_shell(
            self.functions("snapshot_stream_state", "restore_stream_state")
            + "\nactive_source=miruro; active_server=auto; provider_origin=https://o.example;"
            " snapshot_stream_state; provider_origin=''; restore_stream_state;"
            ' printf "%s" "$provider_origin"'
        )
        self.assertEqual(out, "https://o.example")

    def run_download(self, tool, url):
        with tempfile.TemporaryDirectory() as tmp:
            bindir = pathlib.Path(tmp)
            for name in ("yt-dlp", "ffmpeg", "aria2c"):
                if name == tool or (tool == "ffmpeg" and name == "ffmpeg") or (tool == "aria2c" and name == "aria2c"):
                    fake = bindir / name
                    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$(dirname "$0")/args"\n')
                    fake.chmod(0o755)
            out = self.run_shell(
                self.functions("download")
                + f"""
PATH='{tmp}':/usr/bin:/bin
m3u8_refr=''
refr_flag='--referrer=https://r.example/'
provider_origin='https://o.example'
download_dir='{tmp}'
download '{url}' ep1
cat '{tmp}/args'
"""
            )
            return out.splitlines()

    def test_ytdlp_download_sends_origin_and_referer(self):
        args = self.run_download("yt-dlp", "https://cdn.example/m.m3u8")
        self.assertIn("Origin:https://o.example", args)
        self.assertEqual(args[args.index("--referer") + 1], "https://r.example/")

    def test_ffmpeg_download_sends_origin(self):
        args = self.run_download("ffmpeg", "https://cdn.example/m.m3u8")
        # ffmpeg appends the trailing CRLF itself when it is missing.
        self.assertEqual(args[args.index("-headers") + 1], "Origin: https://o.example")

    def test_aria2c_download_sends_origin(self):
        args = self.run_download("aria2c", "https://cdn.example/v.mp4")
        self.assertIn("--header=Origin: https://o.example", args)

    def test_vlc_goes_through_proxy_when_origin_is_required(self):
        out = self.run_shell(
            self.functions("animux_hls_prefetch_eligible")
            + "\nplayer_function=vlc; episode=https://cdn.example/m.m3u8; provider_protocol='';"
            " selected_protocol=''; provider_origin=https://o.example;"
            " animux_hls_prefetch_eligible && echo yes; provider_origin='';"
            " animux_hls_prefetch_eligible && echo no-origin; true"
        )
        self.assertEqual(out.split(), ["yes"])

    def test_dispatch_prepares_proxy_url_for_vlc_and_other_mpv_players(self):
        self.assertIn('mpv* | *iina* | vlc* | flatpak_mpv | *yncpla*) animux_prepare_play_url ;;', self.source)
        vlc_line = next(l for l in self.source.splitlines() if l.strip().startswith("vlc*) nohup"))
        self.assertIn('"$_animux_play_url"', vlc_line)
        for prefix in ("flatpak_mpv) flatpak run", "*yncpla*) nohup", "android_mpv) "):
            line = next(l for l in self.source.splitlines() if l.strip().startswith(prefix))
            self.assertIn("provider_origin", line, prefix)


if __name__ == "__main__":
    unittest.main()
