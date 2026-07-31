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


class StreamProfileShellTests(ShellHarness):
    def test_default_profile_is_argument_identical_and_does_not_query_mpv(self):
        output = self.run_shell(
            self.functions(
                "mpv_option_supported", "build_stream_player_options"
            )
            + """
mpv() { printf '%s\n' unexpected; return 1; }
stream_profile=default
player_function=mpv
stream_player_options=preexisting
build_stream_player_options
printf '%s' "$stream_player_options"
"""
        )
        self.assertEqual(output, "")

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
