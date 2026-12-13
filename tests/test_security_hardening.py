"""Security regression tests (docs/security/SECURITY_AUDIT.md).

Each test names the finding it pins. Provider data is untrusted: these tests
feed hostile values through the real code paths and check what reaches the
player, the network layer, or the file system.
"""

import contextlib
import io
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_shell_streaming_and_bridge import ShellHarness  # noqa: E402

PLAY_STUBS = r"""
status_msg() { :; }
player_label() { printf 'player'; }
animux_should_use_web_player() { return 1; }
animux_debug_enabled() { return 1; }
animux_prepare_play_url() { _animux_play_url="$episode"; }
record_playback_success() { return 0; }
retry_next_server_after_open_failure() { return 1; }
pgrep() { return 1; }
"""

FAKE_PLAYER = '#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done > "$ARGS_FILE.tmp"\nmv "$ARGS_FILE.tmp" "$ARGS_FILE"\n'


class PlayerLaunchSecurityTests(ShellHarness):
    """SEC-01 (TLS disabled in mpv) and SEC-02 (argument injection into mpv)."""

    def launch(self, player, **values):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = pathlib.Path(tmp) / "bin"
            bin_dir.mkdir()
            for name in ("mpv", "iina", "flatpak", "syncplay"):
                fake = bin_dir / name
                fake.write_text(FAKE_PLAYER)
                fake.chmod(0o755)
            args_file = pathlib.Path(tmp) / "args"
            assignments = "\n".join(f"{key}={_sh_quote(value)}" for key, value in {
                "player_function": player,
                "episode": "https://cdn.example/v.mp4",
                "allanime_title": "Show ",
                "ep_no": "1",
                "skip_intro": "0",
                "skip_flag": "",
                "log_episode": "0",
                "no_detach": "1",
                "exit_after_play": "0",
                "use_external_menu": "0",
                "stream_player_options": "",
                "refr_flag": "--referrer=https://site.example/",
                "provider_origin": "",
                "provider_audio_lang": "",
                "provider_subtitle_url": "",
                **values,
            }.items())
            self.run_shell(
                self.functions("play_episode") + PLAY_STUBS + assignments + "\nplay_episode\n",
                env={"PATH": f"{bin_dir}:{os.environ['PATH']}", "ARGS_FILE": str(args_file)},
            )
            deadline = time.monotonic() + 5
            while not args_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            return args_file.read_text().splitlines()

    def test_every_mpv_family_player_verifies_tls_certificates(self):
        cases = {
            ("mpv", "1"): "--tls-verify=yes",
            ("mpv", "0"): "--tls-verify=yes",
            ("iina", "1"): "--mpv-tls-verify=yes",
            ("flatpak_mpv", "1"): "--tls-verify=yes",
            ("syncplay", "1"): "--tls-verify=yes",
        }
        for (player, no_detach), expected in cases.items():
            with self.subTest(player=player, no_detach=no_detach):
                args = self.launch(player, no_detach=no_detach)
                self.assertIn(expected, args)
                self.assertFalse([a for a in args if "tls-verify=no" in a], args)

    def test_no_launch_line_disables_tls_verification(self):
        self.assertNotIn("tls-verify=no", self.source)

    def test_hostile_provider_values_cannot_add_player_options(self):
        hostile = {
            "provider_subtitle_url": "https://s.example/a.vtt --log-file=/tmp/pwn",
            "provider_origin": "https://o.example --o=/tmp/pwn",
            "refr_flag": "--referrer=https://r.example/ --script=/tmp/pwn.lua",
            "provider_audio_lang": "en --input-ipc-server=/tmp/pwn",
        }
        for player in ("mpv", "iina"):
            with self.subTest(player=player):
                args = self.launch(player, **hostile)
                injected = [a for a in args if a.startswith(("--log-file", "--o=", "--script", "--input-ipc"))]
                self.assertEqual(injected, [], args)
                prefix = "--mpv-" if player == "iina" else "--"
                self.assertIn(f"{prefix}sub-file=https://s.example/a.vtt --log-file=/tmp/pwn", args)


def _sh_quote(value):
    return "'" + str(value).replace("'", "'\"'\"'") + "'"


class EpisodeResultSanitizingTests(unittest.TestCase):
    """SEC-02: provider metadata printed for the shell must be single-line, http(s) only."""

    def render(self, **fields):
        import extractor
        result = {"url": "https://cdn.example/v.m3u8", "extractor": "miruro", **fields}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            extractor.print_episode_result(result, include_server=True)
        return out.getvalue().splitlines()

    def test_clean_values_are_printed_unchanged(self):
        lines = self.render(
            referer="https://site.example/watch?id=1",
            origin="https://site.example",
            subtitle_url="https://subs.example/en.vtt?sig=abc",
            subtitle_lang="en",
        )
        self.assertIn("referer >https://site.example/watch?id=1", lines)
        self.assertIn("origin >https://site.example", lines)
        self.assertIn("subtitle_url >https://subs.example/en.vtt?sig=abc", lines)

    def test_values_with_whitespace_or_control_characters_are_dropped(self):
        lines = self.render(
            subtitle_url="https://subs.example/a.vtt --log-file=/tmp/x",
            referer="https://site.example/\nbest >https://evil.example/v.m3u8",
            matched_title="Show\nbest >https://evil.example/v.m3u8",
        )
        self.assertFalse([l for l in lines if l.startswith("subtitle_url >")], lines)
        self.assertFalse([l for l in lines if l.startswith("referer >")], lines)
        self.assertEqual([l for l in lines if "evil.example" in l], [], lines)

    def test_non_http_schemes_are_dropped(self):
        lines = self.render(
            subtitle_url="file:///etc/passwd",
            referer="javascript:alert(1)",
            origin="https://o.example/path,X-Evil: 1",
        )
        self.assertEqual([l for l in lines if l.split(" >")[0] in {"subtitle_url", "referer", "origin"}], [], lines)

    def test_stream_url_must_be_http_without_whitespace(self):
        import extractor
        for bad in ("file:///etc/passwd", "https://cdn.example/a b.m3u8", "--exec=id"):
            with self.subTest(url=bad):
                with self.assertRaises(ValueError):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        extractor.print_episode_result({"url": bad, "extractor": "x"})


class SubprocessOptionInjectionTests(unittest.TestCase):
    """SEC-03: a URL can never be parsed as an option by yt-dlp or curl-cffi."""

    def capture(self, call):
        commands = []

        def fake_run(cmd, *args, **kwargs):
            commands.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 1, "", "")

        from unittest import mock
        with mock.patch("subprocess.run", fake_run), mock.patch("shutil.which", return_value="/usr/bin/x"):
            with contextlib.redirect_stderr(io.StringIO()):
                call()
        return commands

    def assert_url_after_separator(self, commands, url):
        self.assertTrue(commands)
        for cmd in commands:
            self.assertIn("--", cmd, cmd)
            self.assertEqual(cmd[cmd.index("--") + 1], url, cmd)

    def test_ytdlp_receives_the_url_after_end_of_options(self):
        from extractors.base import BaseAnimeExtractor
        url = "--exec=touch /tmp/pwn"
        extractor = BaseAnimeExtractor()
        self.assert_url_after_separator(self.capture(lambda: extractor._get_url_via_ytdlp(url, "https://r.example/")), url)

    def test_animeflv_ytdlp_fallbacks_use_end_of_options(self):
        from extractors.animeflv import AnimeFLVExtractor
        url = "--exec=touch /tmp/pwn"
        extractor = AnimeFLVExtractor()
        commands = self.capture(lambda: extractor._get_url_via_ytdlp_impersonate(url))
        commands = [c for c in commands if c and c[0] == "yt-dlp"]
        self.assert_url_after_separator(commands, url)

    def test_animeflv_never_reads_browser_cookies(self):
        source = (ROOT / "extractors" / "animeflv.py").read_text(encoding="utf-8")
        self.assertNotIn("--cookies-from-browser", source)


class LocalSchemeTests(unittest.TestCase):
    """SEC-04: extractor HTTP helpers refuse file:, ftp: and data: URLs."""

    def test_download_webpage_cannot_read_local_files(self):
        from extractors.base import BaseAnimeExtractor
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as handle:
            handle.write("SECRET-LOCAL-CONTENT")
        try:
            extractor = BaseAnimeExtractor()
            with contextlib.redirect_stderr(io.StringIO()):
                page = extractor._download_webpage(pathlib.Path(handle.name).as_uri())
                text = extractor._request_text(pathlib.Path(handle.name).as_uri())
            self.assertNotIn("SECRET-LOCAL-CONTENT", page)
            self.assertNotIn("SECRET-LOCAL-CONTENT", text)
        finally:
            os.unlink(handle.name)

    def test_data_urls_are_refused(self):
        from extractors.base import BaseAnimeExtractor
        extractor = BaseAnimeExtractor()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(extractor._download_webpage("data:text/html,SECRET"), "")


class WebPlayerSandboxTests(ShellHarness):
    """SEC-08: the provider iframe cannot navigate the top page, open popups or read the referrer."""

    def test_iframe_is_sandboxed_without_top_navigation_or_popups(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.run_shell(
                self.functions("html_escape_attr", "animux_create_web_player")
                + "\nscript_dir=/nonexistent\nanimux_create_web_player 'https://megaplay.example/stream/1'\n",
                env={"TMPDIR": tmp},
            ).strip()
            html = pathlib.Path(out).read_text()
        self.assertIn('sandbox="allow-scripts allow-same-origin allow-presentation"', html)
        self.assertNotIn("allow-top-navigation", html)
        self.assertNotIn("allow-popups", html)
        self.assertIn('referrerpolicy="no-referrer"', html)
        self.assertIn("Content-Security-Policy", html)

    def test_non_https_iframe_urls_are_refused(self):
        script = (
            self.functions("html_escape_attr", "animux_create_web_player")
            + "\nscript_dir=/nonexistent\nanimux_create_web_player 'javascript:alert(1)' && echo CREATED\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(["sh", "-c", script], text=True, capture_output=True,
                                    env={**os.environ, "TMPDIR": tmp})
        self.assertNotIn("CREATED", result.stdout)



class _PlaylistUpstream:
    """A local HTTP server whose playlist points wherever the test says."""

    def __init__(self, playlist, big_body=b""):
        import http.server
        import threading

        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/master.m3u8"):
                    body = outer.playlist.encode()
                elif self.path.startswith("/big"):
                    body = outer.big_body
                elif self.path.startswith("/seg"):
                    body = b"SEGMENT"
                else:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.playlist = playlist
        self.big_body = big_body
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _get(url):
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class HlsProxyUpstreamValidationTests(unittest.TestCase):
    """SEC-05: the HLS proxy fetches only http(s) URLs, never local files or internal hosts."""

    def start(self, upstream_url, **kwargs):
        from extractors.hls_proxy import HlsPrefetchProxy
        proxy = HlsPrefetchProxy(upstream_url, ahead=0, retries=1, timeout=5, **kwargs)
        proxy.start()
        self.addCleanup(proxy.stop)
        return proxy

    def test_playlist_entries_cannot_read_local_files(self):
        with tempfile.NamedTemporaryFile("w", suffix=".ts", delete=False) as handle:
            handle.write("SECRET-LOCAL-CONTENT")
        self.addCleanup(os.unlink, handle.name)
        upstream = _PlaylistUpstream(
            "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n"
            + pathlib.Path(handle.name).as_uri() + "\n#EXT-X-ENDLIST\n"
        )
        self.addCleanup(upstream.close)
        proxy = self.start(upstream.base + "/master.m3u8")
        status, playlist = _get(proxy.url)
        self.assertEqual(status, 200)
        segment = [l for l in playlist.decode().splitlines() if l and not l.startswith("#")][0]
        status, body = _get(segment)
        self.assertNotEqual(status, 200)
        self.assertNotIn(b"SECRET-LOCAL-CONTENT", body)

    def test_public_streams_cannot_reach_internal_hosts(self):
        from extractors.hls_proxy import HlsPrefetchProxy
        proxy = HlsPrefetchProxy("https://cdn.example/master.m3u8", retries=1)
        for internal in (
            "http://127.0.0.1:631/", "http://localhost/admin", "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/", "http://192.168.1.1/", "http://[::1]/", "file:///etc/passwd",
        ):
            with self.subTest(url=internal):
                with self.assertRaises(Exception) as caught:
                    proxy._fetch(internal)
                self.assertIn("blocked", str(caught.exception))

    def test_redirects_from_public_streams_to_internal_hosts_are_refused(self):
        import urllib.error
        import urllib.request
        from extractors.hls_proxy import HlsPrefetchProxy
        proxy = HlsPrefetchProxy("https://cdn.example/master.m3u8", retries=1)
        handler = proxy._redirect_handler
        request = urllib.request.Request("https://cdn.example/seg.ts")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(request, None, 302, "Found", {}, "http://192.168.1.1/x")
        self.assertIsNotNone(
            handler.redirect_request(request, None, 302, "Found", {}, "https://cdn2.example/seg.ts")
        )

    def test_oversized_upstream_responses_are_refused(self):
        upstream = _PlaylistUpstream("#EXTM3U\n" + "#EXT-X-COMMENT:" + "x" * 4096 + "\n")
        self.addCleanup(upstream.close)
        proxy = self.start(upstream.base + "/master.m3u8", max_playlist_bytes=1024)
        status, _ = _get(proxy.url)
        self.assertEqual(status, 502)

    def test_proxy_paths_carry_an_unguessable_secret(self):
        upstream = _PlaylistUpstream("#EXTM3U\n#EXTINF:4,\n/seg0.ts\n#EXT-X-ENDLIST\n")
        self.addCleanup(upstream.close)
        proxy = self.start(upstream.base + "/master.m3u8")
        import re
        match = re.match(r"^http://127\.0\.0\.1:(\d+)/([A-Za-z0-9_-]{22,})/p/0\.m3u8$", proxy.url)
        self.assertIsNotNone(match, proxy.url)
        port = match.group(1)
        self.assertEqual(_get(f"http://127.0.0.1:{port}/p/0.m3u8")[0], 404)
        self.assertEqual(_get(f"http://127.0.0.1:{port}/wrongsecretwrongsecret00/p/0.m3u8")[0], 404)
        self.assertEqual(_get(proxy.url)[0], 200)


class PageSizeLimitTests(unittest.TestCase):
    """SEC-06: a provider cannot exhaust memory with an endless page."""

    def test_pages_over_the_limit_are_discarded(self):
        from unittest import mock
        from extractors import base
        upstream = _PlaylistUpstream("", big_body=b"A" * 4096)
        self.addCleanup(upstream.close)
        extractor = base.BaseAnimeExtractor()
        with mock.patch.object(base, "MAX_PAGE_BYTES", 1024), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(extractor._download_webpage(upstream.base + "/big"), "")
            self.assertEqual(extractor._request_text(upstream.base + "/big"), "")


class MobileFacadeUrlTests(unittest.TestCase):
    """SEC-07: the Android facade never downloads subtitles from non-https URLs."""

    def test_subtitle_refuses_local_and_non_https_urls(self):
        import json
        sys.path.insert(0, str(ROOT / "android" / "app" / "src" / "main" / "python"))
        import mobile_api
        with tempfile.TemporaryDirectory() as tmp:
            secret = pathlib.Path(tmp) / "library.json"
            secret.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nSECRET\n")
            for url in (secret.as_uri(), "ftp://example.com/a.vtt", "data:text/vtt,WEBVTT"):
                with self.subTest(url=url):
                    reply = json.loads(mobile_api.subtitle(url, "", "", cache_dir=tmp))
                    self.assertFalse(reply["ok"], reply)
            self.assertEqual(sorted(p.name for p in pathlib.Path(tmp).iterdir()), ["library.json"])


class MobileFacadeEpisodeTests(unittest.TestCase):
    """SEC-07: stream metadata handed to the Android player is validated like the shell's."""

    def resolve(self, result):
        import json
        from unittest import mock
        sys.path.insert(0, str(ROOT / "android" / "app" / "src" / "main" / "python"))
        import mobile_api

        class Fake:
            def get_episode(self, *args, **kwargs):
                return {"extractor": "fake", **result}

        with mock.patch.object(mobile_api, "_extractor", Fake()):
            return json.loads(mobile_api.episode("id", "1", "en", False, "Show"))

    def test_non_http_stream_urls_are_errors(self):
        for url in ("file:///data/data/com.animux.app/files/library.json", "content://x/y", "https://a b/c"):
            with self.subTest(url=url):
                self.assertFalse(self.resolve({"url": url})["ok"])

    def test_unsafe_side_urls_are_cleared(self):
        reply = self.resolve({
            "url": "https://cdn.example/v.m3u8",
            "subtitle_url": "file:///etc/passwd",
            "referer": "javascript:alert(1)",
            "origin": "https://o.example/path",
        })
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(reply["result"]["subtitle_url"], "")
        self.assertEqual(reply["result"]["referer"], "")
        self.assertEqual(reply["result"]["origin"], "")
        self.assertEqual(reply["result"]["url"], "https://cdn.example/v.m3u8")

    def test_proxy_start_refuses_non_http_urls(self):
        import json
        sys.path.insert(0, str(ROOT / "android" / "app" / "src" / "main" / "python"))
        import mobile_api
        reply = json.loads(mobile_api.proxy_start("file:///etc/passwd", "", ""))
        self.assertFalse(reply["ok"], reply)


class HistoryFileTests(ShellHarness):
    """SEC-12: provider titles cannot break, wipe or execute through the history file; it stays private."""

    def update(self, histfile, ep_no, ident, title):
        self.run_shell(
            self.functions("update_history")
            + f"\nhistfile={_sh_quote(histfile)}\nep_no={_sh_quote(ep_no)}\nid={_sh_quote(ident)}\ntitle={_sh_quote(title)}\nupdate_history\n"
        )

    def test_hostile_titles_are_stored_literally_and_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist = pathlib.Path(tmp) / "ani-hsts"
            marker = pathlib.Path(tmp) / "pwned"
            hist.write_text("3\tjkanime:https://jkanime.net/a/\tKeep Me\n")
            hostile = f"x;touch {marker};#|e"
            self.update(hist, "1", "gogoanime:evil|e", hostile)
            self.update(hist, "2", "gogoanime:evil|e", hostile + " & \\1")
            self.assertFalse(marker.exists())
            lines = hist.read_text().splitlines()
            self.assertIn("3\tjkanime:https://jkanime.net/a/\tKeep Me", lines)
            self.assertIn("2\tgogoanime:evil|e\t" + hostile + " & \\1", lines)
            self.assertEqual(len(lines), 2, lines)

    def test_history_file_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            hist = pathlib.Path(tmp) / "ani-hsts"
            hist.write_text("")
            hist.chmod(0o644)
            self.update(hist, "1", "miruro:a", "Frieren")
            self.assertEqual(stat.S_IMODE(hist.stat().st_mode), 0o600)

if __name__ == "__main__":
    unittest.main()


class DownloadSecurityTests(ShellHarness):
    """SEC-24: `animux -d` disabled TLS in aria2c, passed the provider title
    unfiltered into the output path, and put the URL before `--` in yt-dlp."""

    HOSTILE_TITLE = "../../evil/%(id)s -x Episode 1"

    def download(self, url, tool, title=HOSTILE_TITLE):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = pathlib.Path(tmp) / "bin"
            bin_dir.mkdir()
            names = {"aria2c", "ffmpeg"} | ({"yt-dlp"} if tool == "yt-dlp" else set())
            for name in names:
                fake = bin_dir / name
                fake.write_text(FAKE_PLAYER)
                fake.chmod(0o755)
            path = f"{bin_dir}:/usr/bin:/bin"
            args_file = pathlib.Path(tmp) / "args"
            download_dir = pathlib.Path(tmp) / "dl"
            script = (
                self.functions("download")
                + f"\ndownload_dir={_sh_quote(str(download_dir))}\n"
                + "refr_flag='--referrer=https://site.example/'\nprovider_origin=''\niSH_DownFix=''\n"
                + f"download {_sh_quote(url)} {_sh_quote(title)}\n"
            )
            self.run_shell(script, env={"PATH": path, "ARGS_FILE": str(args_file)})
            return args_file.read_text().splitlines(), str(download_dir)

    def assert_inside(self, output_path, download_dir):
        self.assertEqual(os.path.dirname(output_path), download_dir, output_path)
        name = os.path.basename(output_path)
        self.assertNotIn("%", name)
        self.assertFalse(name.startswith((".", "-")), name)

    def test_aria2c_verifies_tls_certificates(self):
        args, _ = self.download("https://cdn.example/v.mp4", "aria2c")
        self.assertIn("--check-certificate=true", args)
        self.assertNotIn("--check-certificate=false", args)
        self.assertNotIn("check-certificate=false", self.source)

    def test_aria2c_output_name_stays_in_download_dir(self):
        args, download_dir = self.download("https://cdn.example/v.mp4", "aria2c")
        name = args[args.index("-o") + 1]
        self.assertNotIn("/", name)
        self.assert_inside(os.path.join(download_dir, name), download_dir)

    def test_ytdlp_output_stays_in_download_dir_and_url_follows_double_dash(self):
        url = "https://cdn.example/master.m3u8"
        args, download_dir = self.download(url, "yt-dlp")
        self.assertEqual(args[args.index("--") + 1], url)
        self.assert_inside(args[args.index("-o") + 1], download_dir)

    def test_ffmpeg_output_stays_in_download_dir(self):
        args, download_dir = self.download("https://cdn.example/master.m3u8", "ffmpeg")
        self.assert_inside(args[-1], download_dir)
