
import os
import pathlib
import re
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
ANIMUX = ROOT / "animux"


class ShellHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ANIMUX.read_text(encoding="utf-8")

    def functions(self, *names):
        chunks = []
        function_positions = [
            (match.start(), match.group(1))
            for match in re.finditer(
                r"^([a-zA-Z_][a-zA-Z0-9_]*)\(\) \{",
                self.source,
                re.MULTILINE,
            )
        ]
        for name in names:
            start = next(pos for pos, item in function_positions if item == name)
            end = next(
                (
                    pos for pos, _ in function_positions
                    if pos > start
                ),
                len(self.source),
            )
            chunks.append(self.source[start:end])
        return "\n".join(chunks)

    def run_shell(self, script, env=None):
        result = subprocess.run(
            ["sh", "-c", script],
            text=True,
            capture_output=True,
            env={**os.environ, "LC_ALL": "C", **(env or {})},
            check=True,
        )
        return result.stdout


BUFFER_VARS = """
stream_cache_secs=600
stream_readahead_secs=600
stream_demuxer_max_bytes=512MiB
stream_network_timeout=15
"""

ALL_MPV_OPTIONS = """
mpv() {
  printf '%s\n' \
    ' --cache Flag' \
    ' --cache-secs Double' \
    ' --cache-pause-wait Float' \
    ' --demuxer-readahead-secs Double' \
    ' --demuxer-max-bytes ByteSize' \
    ' --network-timeout Double'
}
"""


class StreamProfileShellTests(ShellHarness):
    def test_default_profile_buffers_aggressively_in_mpv(self):
        output = self.run_shell(
            self.functions(
                "mpv_option_supported", "build_stream_player_options"
            )
            + ALL_MPV_OPTIONS
            + BUFFER_VARS
            + """
stream_profile=default
player_function=mpv
stream_player_options=preexisting
build_stream_player_options
printf '%s' "$stream_player_options"
"""
        )
        self.assertNotIn("preexisting", output)
        self.assertIn("--cache=yes", output)
        self.assertIn("--cache-secs=600", output)
        self.assertIn("--demuxer-readahead-secs=600", output)
        self.assertIn("--demuxer-max-bytes=512MiB", output)
        self.assertIn("--cache-pause-wait=5", output)

    def test_iina_receives_buffer_options_with_mpv_prefix(self):
        for player in ("iina", "/Applications/IINA.app/Contents/MacOS/iina-cli"):
            with self.subTest(player=player):
                output = self.run_shell(
                    self.functions(
                        "mpv_option_supported", "build_stream_player_options"
                    )
                    + BUFFER_VARS
                    + f"""
iina() {{ printf '%s\\n' unexpected; return 1; }}
stream_profile=default
player_function='{player}'
build_stream_player_options
printf '%s' "$stream_player_options"
"""
                )
                self.assertNotIn("unexpected", output)
                self.assertIn("--mpv-cache=yes", output)
                self.assertIn("--mpv-cache-secs=600", output)
                self.assertIn("--mpv-demuxer-readahead-secs=600", output)
                self.assertIn("--mpv-demuxer-max-bytes=512MiB", output)
                self.assertIn("--mpv-cache-pause-wait=5", output)
                self.assertNotIn(" --cache=", output)

    def test_low_latency_profile_adds_no_buffer_options(self):
        output = self.run_shell(
            self.functions(
                "mpv_option_supported", "build_stream_player_options"
            )
            + ALL_MPV_OPTIONS
            + BUFFER_VARS
            + """
stream_profile=low-latency
player_function=mpv
build_stream_player_options
printf '%s' "$stream_player_options"
"""
        )
        self.assertEqual(output, "")

    def test_iina_launch_lines_pass_stream_player_options(self):
        iina_lines = [
            line for line in self.source.splitlines()
            if "nohup $player_function --no-stdin" in line
        ]
        self.assertEqual(len(iina_lines), 2)
        for line in iina_lines:
            self.assertIn("$stream_player_options", line)

    def test_buffer_defaults_hold_several_minutes_of_video(self):
        self.assertIn("ANI_CLI_CACHE_SECS:-600}", self.source)
        self.assertIn("ANI_CLI_READAHEAD_SECS:-600}", self.source)
        self.assertIn("ANI_CLI_DEMUXER_MAX_BYTES:-512MiB}", self.source)

    def test_stable_adds_only_options_reported_by_installed_mpv(self):
        output = self.run_shell(
            self.functions(
                "mpv_option_supported", "build_stream_player_options"
            )
            + """
mpv() {
  printf '%s\n' \
    ' --cache Flag' \
    ' --cache-secs Double' \
    ' --demuxer-max-bytes ByteSize' \
    ' --network-timeout Double'
}
stream_profile=stable
player_function=mpv
stream_cache_secs=30
stream_readahead_secs=30
stream_demuxer_max_bytes=150MiB
stream_network_timeout=15
build_stream_player_options
printf '%s' "$stream_player_options"
"""
        )
        self.assertIn("--cache=yes", output)
        self.assertIn("--cache-secs=30", output)
        self.assertIn("--demuxer-max-bytes=150MiB", output)
        self.assertIn("--network-timeout=15", output)
        self.assertNotIn("--demuxer-readahead-secs", output)

    def test_non_mpv_players_receive_no_mpv_options(self):
        output = self.run_shell(
            self.functions(
                "mpv_option_supported", "build_stream_player_options"
            )
            + """
stream_profile=stable
player_function=vlc
stream_cache_secs=30
stream_readahead_secs=30
stream_demuxer_max_bytes=150MiB
stream_network_timeout=15
build_stream_player_options
printf '%s' "$stream_player_options"
"""
        )
        self.assertEqual(output, "")

    def test_stream_tuning_values_are_validated(self):
        for variable, value in (
            ("ANIMUX_CACHE_SECS", "3.5"),
            ("ANIMUX_READAHEAD_SECS", "-1"),
            ("ANIMUX_NETWORK_TIMEOUT", "0"),
            ("ANIMUX_DEMUXER_MAX_BYTES", "150;touch-bad"),
        ):
            with self.subTest(variable=variable):
                result = subprocess.run(
                    [str(ANIMUX), "--doctor"],
                    text=True,
                    capture_output=True,
                    env={
                        **os.environ,
                        "ANIMUX_PLAYER": "debug",
                        variable: value,
                    },
                )
                self.assertNotEqual(result.returncode, 0)


class EnglishTrackForwardingTests(ShellHarness):
    def test_anizone_audio_and_subtitles_are_forwarded_to_mpv_and_iina(self):
        self.assertIn('provider_audio_lang=', self.source)
        self.assertIn('provider_subtitle_url=', self.source)
        self.assertIn('--alang=$provider_audio_lang', self.source)
        self.assertIn('--sub-file=$provider_subtitle_url', self.source)
        self.assertIn('--mpv-alang=$provider_audio_lang', self.source)
        self.assertIn('--mpv-sub-file=$provider_subtitle_url', self.source)


class EnvironmentBridgeParityTests(ShellHarness):
    def test_every_explicit_animux_bridge_preserves_values_and_precedence(self):
        prefix = self.source.split("# Metadata cache.", 1)[0]
        variables = re.findall(
            r'^\[ "\$\{(ANIMUX_[A-Z0-9_]+)\+x\}" = x \] && '
            r'(ANI_CLI_[A-Z0-9_]+)=',
            prefix,
            re.MULTILINE,
        )
        self.assertGreater(len(variables), 40)
        special = " spaces\n$(:) `literal` ; & | < > ' \" "
        for public, legacy in variables:
            with self.subTest(variable=public):
                output = self.run_shell(
                    prefix + f'\nprintf "%s" "${{{legacy}-__unset__}}"\n',
                    {public: special, legacy: "legacy"},
                )
                self.assertEqual(output, special)
                output = self.run_shell(
                    prefix + f'\nprintf "<%s>" "${{{legacy}-__unset__}}"\n',
                    {public: "", legacy: "legacy"},
                )
                self.assertEqual(output, "<>")

    def test_undefined_public_variable_keeps_legacy_value(self):
        prefix = self.source.split("# Metadata cache.", 1)[0]
        env = dict(os.environ)
        env.pop("ANIMUX_SERVER", None)
        env["ANI_CLI_SERVER"] = "legacy value"
        result = subprocess.run(
            ["sh", "-c", prefix + '\nprintf "%s" "$ANI_CLI_SERVER"\n'],
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        self.assertEqual(result.stdout, "legacy value")

    def test_doctor_cleans_all_created_state_and_cache_directories(self):
        with tempfile.TemporaryDirectory() as tempdir:
            state = pathlib.Path(tempdir) / "missing" / "state"
            cache = pathlib.Path(tempdir) / "missing" / "cache"
            result = subprocess.run(
                [str(ANIMUX), "--doctor"],
                text=True,
                capture_output=True,
                env={
                    **os.environ,
                    "ANIMUX_PLAYER": "debug",
                    "XDG_STATE_HOME": str(state),
                    "XDG_CACHE_HOME": str(cache),
                },
                check=True,
            )
            self.assertIn("Doctor result: ready", result.stdout)
            self.assertFalse(state.exists())
            self.assertFalse(cache.exists())


if __name__ == "__main__":
    unittest.main()




class HlsPrefetchShellTests(ShellHarness):
    def run_prepare(self, player, url, extractor_body, extra=""):
        with tempfile.TemporaryDirectory() as tmp:
            fake = pathlib.Path(tmp) / "anime-extractor"
            fake.write_text("#!/bin/sh\n" + extractor_body)
            fake.chmod(0o755)
            return self.run_shell(
                self.functions("animux_hls_prefetch_eligible", "animux_prepare_play_url")
                + f"""
animux_anime_extractor='{fake}'
player_function='{player}'
episode='{url}'
refr_flag='--referrer=https://site.example/'
provider_origin=''
provider_protocol=''
selected_protocol=''
{extra}
animux_prepare_play_url
printf '%s|%s' "$_animux_play_url" "$(cat '{tmp}/args' 2>/dev/null)"
""",
                env={"TMPDIR": tmp},
            )

    FAKE_PROXY = (
        'printf "%s\\n" "$@" > "$(dirname "$0")/args"\n'
        'printf "%s\\n" http://127.0.0.1:4321/p/0.m3u8\n'
        "sleep 30\n"
    )

    def test_hls_streams_are_played_through_the_local_prefetch_proxy(self):
        for player in ("mpv", "iina", "/Applications/IINA.app/Contents/MacOS/iina-cli"):
            with self.subTest(player=player):
                output = self.run_prepare(
                    player, "https://cdn.example/x/master.m3u8?token=1", self.FAKE_PROXY
                )
                url, args = output.split("|", 1)
                self.assertEqual(url, "http://127.0.0.1:4321/p/0.m3u8")
                self.assertEqual(
                    args.split(),
                    ["hls-proxy", "--referer", "https://site.example/",
                     "https://cdn.example/x/master.m3u8?token=1"],
                )

    def test_origin_is_forwarded_to_the_proxy_when_present(self):
        output = self.run_prepare(
            "mpv", "https://cdn.example/x/master.m3u8", self.FAKE_PROXY,
            extra="provider_origin=https://o.example",
        )
        _, args = output.split("|", 1)
        self.assertEqual(
            args.split(),
            ["hls-proxy", "--referer", "https://site.example/",
             "--origin", "https://o.example", "https://cdn.example/x/master.m3u8"],
        )

    def test_direct_mpv_and_iina_receive_origin_header(self):
        # Quoted: a provider value stays one argument (SEC-02).
        self.assertIn('${provider_origin:+"--http-header-fields=Origin:$provider_origin"}', self.source)
        self.assertIn('${provider_origin:+"--mpv-http-header-fields=Origin:$provider_origin"}', self.source)

    def test_protocol_metadata_marks_extensionless_hls(self):
        output = self.run_prepare(
            "mpv", "https://cdn.example/stream?id=9", self.FAKE_PROXY,
            extra="provider_protocol=m3u8_native",
        )
        self.assertTrue(output.startswith("http://127.0.0.1:4321/"))

    def test_direct_files_other_players_and_opt_out_keep_the_original_url(self):
        cases = (
            ("mpv", "https://cdn.example/x/video.mp4", ""),
            ("vlc", "https://cdn.example/x/master.m3u8", ""),
            ("mpv", "https://cdn.example/x/master.m3u8", "ANIMUX_HLS_PREFETCH=0"),
        )
        for player, url, extra in cases:
            with self.subTest(player=player, url=url, extra=extra):
                output = self.run_prepare(player, url, self.FAKE_PROXY, extra=extra)
                self.assertEqual(output, f"{url}|")

    def test_proxy_start_failure_falls_back_to_the_original_url(self):
        output = self.run_prepare(
            "mpv", "https://cdn.example/x/master.m3u8", "exit 1\n"
        )
        self.assertEqual(output, "https://cdn.example/x/master.m3u8|")

    def test_mpv_and_iina_launch_the_prepared_url(self):
        launch_lines = [
            line for line in self.source.splitlines()
            if "force-media-title" in line and "$player_function" in line
            and ("mpv-force-media-title" in line or "$skip_flag" in line)
        ]
        self.assertEqual(len(launch_lines), 4)
        for line in launch_lines:
            self.assertIn('"$_animux_play_url"', line)
            self.assertNotIn('"$episode"', line)
