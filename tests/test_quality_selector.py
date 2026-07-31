import os
import pathlib
import re
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
ANIMUX = ROOT / "animux"


class QualitySelectorShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ANIMUX.read_text(encoding="utf-8")
        cls.function_positions = [
            (match.start(), match.group(1))
            for match in re.finditer(
                r"^([a-zA-Z_][a-zA-Z0-9_]*)\(\) \{",
                cls.source,
                re.MULTILINE,
            )
        ]

    def functions(self, *names):
        chunks = []
        for name in names:
            start = next(
                pos for pos, item in self.function_positions if item == name
            )
            end = next(
                (
                    pos
                    for pos, _ in self.function_positions
                    if pos > start
                ),
                len(self.source),
            )
            chunks.append(self.source[start:end])
        return "\n".join(chunks)

    def run_shell(self, body, *names, env=None, check=True):
        result = subprocess.run(
            ["sh", "-c", self.functions(*names) + "\n" + body],
            text=True,
            capture_output=True,
            env={**os.environ, "LC_ALL": "C", **(env or {})},
            check=check,
        )
        return result

    @staticmethod
    def selector_defaults():
        return """
player_function=mpv
provider_ext=
provider_protocol=
provider_referrer=
allanime_refr=https://allanime.invalid/
current_stable_quality=
quality=best
episode=
replay=
result=
refr_flag=
selected_format_id=
"""

    @staticmethod
    def state_defaults():
        return """
active_source=auto
active_server=auto
provider_extractor=fixture
provider_episode_url=
provider_series_url=
current_candidate_id=
current_server_id=
current_server_label=
current_server_source=
current_source_label=
current_matched_title=
current_quality_reason=
stream_output=
stream_error=
"""

    def test_single_quality_skips_launcher_and_uses_internal_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            launch_log = pathlib.Path(tmp) / "launcher"
            play_log = pathlib.Path(tmp) / "played"
            body = (
                self.selector_defaults()
                + self.state_defaults()
                + """
links='best >https://nika.example/path.m3u8?st=secret&e=123'
build_quality_options
launcher() { printf called >>"$LAUNCH_LOG"; }
status_msg() { :; }
play() { printf '%s' "$episode" >"$PLAY_LOG"; episode=; }
change_quality_interactive
printf '%s|%s|%s\n' \
  "$(quality_option_count)" \
  "$([ -e "$LAUNCH_LOG" ] && printf yes || printf no)" \
  "$(cat "$PLAY_LOG")"
"""
            )
            result = self.run_shell(
                body,
                "sanitize_visible_text",
                "build_quality_options",
                "quality_option_count",
                "quality_menu_rows",
                "quality_option_for_request",
                "select_quality",
                "snapshot_stream_state",
                "restore_stream_state",
                "change_quality_interactive",
                env={
                    "LAUNCH_LOG": str(launch_log),
                    "PLAY_LOG": str(play_log),
                },
            )
        self.assertEqual(
            result.stdout.strip(),
            "1|no|https://nika.example/path.m3u8?st=secret&e=123",
        )

    def test_multiple_real_qualities_invoke_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            menu_log = pathlib.Path(tmp) / "menu"
            body = (
                self.selector_defaults()
                + self.state_defaults()
                + """
links='1080p >https://media.invalid/1080.m3u8?token=one
720p >https://media.invalid/720.m3u8?token=two'
build_quality_options
launcher() {
  _input="$(cat)"
  printf '%s\n' "$_input" >"$MENU_LOG"
  printf '%s\n' "$_input" | sed -n '2p'
}
status_msg() { :; }
play() { printf '%s' "$episode"; episode=; }
change_quality_interactive
printf '\nlauncher=%s\n' "$(wc -l <"$MENU_LOG" | tr -d ' ')"
"""
            )
            result = self.run_shell(
                body,
                "sanitize_visible_text",
                "build_quality_options",
                "quality_option_count",
                "quality_menu_rows",
                "quality_option_for_request",
                "select_quality",
                "snapshot_stream_state",
                "restore_stream_state",
                "change_quality_interactive",
                env={"MENU_LOG": str(menu_log)},
            )
            menu = menu_log.read_text(encoding="utf-8")
        self.assertIn("https://media.invalid/720.m3u8?token=two", result.stdout)
        self.assertIn("launcher=2", result.stdout)
        self.assertNotIn("https://", menu)
        self.assertNotIn("token=", menu)

    def test_best_selects_first_best_variant(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
links='1080p >https://media.invalid/1080.m3u8
720p >https://media.invalid/720.m3u8'
build_quality_options
select_quality best
printf '%s|%s\n' "$episode" "$selected_height"
""",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
        )
        self.assertEqual(
            result.stdout.strip(), "https://media.invalid/1080.m3u8|1080"
        )

    def test_numeric_quality_is_respected(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
links='1080p >https://media.invalid/1080.m3u8
720p >https://media.invalid/720.m3u8'
build_quality_options
select_quality 720p
printf '%s|%s\n' "$episode" "$selected_format_id"
""",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
        )
        self.assertEqual(
            result.stdout.strip(), "https://media.invalid/720.m3u8|720p"
        )

    def test_stable_quality_is_respected(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
links='stable >https://media.invalid/stable.m3u8
1080p >https://media.invalid/1080.m3u8'
build_quality_options
select_quality stable
printf '%s|%s\n' "$episode" "$current_quality_label"
""",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
        )
        self.assertEqual(
            result.stdout.strip(), "https://media.invalid/stable.m3u8|Stable"
        )

    def test_signed_url_and_regression_row_never_reach_visible_text(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
links='best >https://nika.example/path.m3u8?st=secret&e=123'
build_quality_options
quality_menu_rows
""",
            "build_quality_options",
            "quality_menu_rows",
        )
        visible = result.stdout.strip()
        self.assertEqual(visible, "Best — HLS")
        self.assertNotIn("https://", visible)
        self.assertNotIn("nika.example", visible)
        self.assertNotIn("secret", visible)

    def test_sensitive_parameters_are_absent_from_visible_text(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
links='best https://label.invalid/x?token=a&signature=b >https://media.invalid/a.m3u8?st=c&e=d&auth=e&key=f'
build_quality_options
quality_menu_rows
""",
            "build_quality_options",
            "quality_menu_rows",
        )
        visible = result.stdout
        for value in (
            "http://",
            "https://",
            "token",
            "signature",
            "st=",
            "e=",
            "auth",
            "key",
        ):
            self.assertNotIn(value, visible)

    def test_private_url_is_retained_and_used_for_playback(self):
        signed = (
            "https://media.invalid/master.m3u8?"
            "token=secret&signature=signed&auth=yes&key=hidden"
        )
        result = self.run_shell(
            self.selector_defaults()
            + """
links="$SIGNED_ROW"
build_quality_options
select_quality best
printf '%s\n' "$episode"
""",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
            env={"SIGNED_ROW": f"best >{signed}"},
        )
        self.assertEqual(result.stdout.strip(), signed)

    def test_unicode_title_and_label_do_not_corrupt_selection(self):
        result = self.run_shell(
            self.selector_defaults()
            + """
title='葬送のフリーレン — Frieren'
links='Óptima >https://media.invalid/unicode.m3u8?token=secret'
build_quality_options
visible="$(quality_menu_rows)"
select_quality best
printf '%s|%s|%s\n' "$title" "$visible" "$episode"
""",
            "build_quality_options",
            "quality_menu_rows",
            "quality_option_for_request",
            "select_quality",
        )
        self.assertEqual(
            result.stdout.strip(),
            "葬送のフリーレン — Frieren|Óptima — HLS|"
            "https://media.invalid/unicode.m3u8?token=secret",
        )

    def test_extremely_long_url_stays_private_and_intact(self):
        signed = "https://media.invalid/master.m3u8?token=" + ("x" * 12000)
        result = self.run_shell(
            self.selector_defaults()
            + """
links="$SIGNED_ROW"
build_quality_options
visible="$(quality_menu_rows)"
select_quality best
printf '%s|%s|%s\n' "${#visible}" "${#episode}" "${episode##*token=}"
""",
            "build_quality_options",
            "quality_menu_rows",
            "quality_option_for_request",
            "select_quality",
            env={"SIGNED_ROW": f"best >{signed}"},
        )
        width, length, token = result.stdout.strip().split("|")
        self.assertLessEqual(int(width), 80)
        self.assertEqual(int(length), len(signed))
        self.assertEqual(len(token), 12000)

    def test_source_change_with_one_quality_skips_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            launch_log = pathlib.Path(tmp) / "launcher"
            body = (
                self.selector_defaults()
                + self.state_defaults()
                + """
launcher() { printf called >>"$LAUNCH_LOG"; }
play() {
  links='best >https://media.invalid/source.m3u8?token=secret'
  build_quality_options
  select_quality best
}
try_source_selection animeflv
printf '%s|%s|%s\n' \
  "$active_source" "$episode" \
  "$([ -e "$LAUNCH_LOG" ] && printf yes || printf no)"
"""
            )
            result = self.run_shell(
                body,
                "build_quality_options",
                "quality_option_for_request",
                "select_quality",
                "reset_stream_state",
                "snapshot_stream_state",
                "restore_stream_state",
                "try_source_selection",
                env={"LAUNCH_LOG": str(launch_log)},
            )
        self.assertEqual(
            result.stdout.strip(),
            "animeflv|https://media.invalid/source.m3u8?token=secret|no",
        )

    def test_server_change_with_one_quality_skips_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            launch_log = pathlib.Path(tmp) / "launcher"
            body = (
                self.selector_defaults()
                + self.state_defaults()
                + """
launcher() { printf called >>"$LAUNCH_LOG"; }
play() {
  links='best >https://media.invalid/server.m3u8?st=secret'
  build_quality_options
  select_quality best
}
try_server_selection animeflv:voe
printf '%s|%s|%s\n' \
  "$active_server" "$episode" \
  "$([ -e "$LAUNCH_LOG" ] && printf yes || printf no)"
"""
            )
            result = self.run_shell(
                body,
                "build_quality_options",
                "quality_option_for_request",
                "select_quality",
                "reset_stream_state",
                "snapshot_stream_state",
                "restore_stream_state",
                "try_server_selection",
                env={"LAUNCH_LOG": str(launch_log)},
            )
        self.assertEqual(
            result.stdout.strip(),
            "animeflv:voe|https://media.invalid/server.m3u8?st=secret|no",
        )

    def test_escape_keeps_current_quality_and_stream(self):
        result = self.run_shell(
            self.selector_defaults()
            + self.state_defaults()
            + """
quality=720p
replay=https://media.invalid/current.m3u8
links='1080p >https://media.invalid/1080.m3u8
720p >https://media.invalid/720.m3u8'
build_quality_options
select_quality 720p
episode=
launcher() { cat >/dev/null; return 130; }
status_msg() { :; }
play() { printf unexpected; return 1; }
change_quality_interactive
printf '%s|%s|%s\n' "$quality" "$replay" "$selected_height"
""",
            "sanitize_visible_text",
            "build_quality_options",
            "quality_option_count",
            "quality_menu_rows",
            "quality_option_for_request",
            "select_quality",
            "snapshot_stream_state",
            "restore_stream_state",
            "change_quality_interactive",
        )
        self.assertEqual(
            result.stdout.strip(),
            "720p|https://media.invalid/current.m3u8|720",
        )

    def test_failed_quality_change_restores_previous_stream(self):
        result = self.run_shell(
            self.selector_defaults()
            + self.state_defaults()
            + """
quality=1080p
replay=https://media.invalid/current.m3u8?token=current
links='1080p >https://media.invalid/1080.m3u8?token=current
720p >https://media.invalid/720.m3u8?token=new'
build_quality_options
select_quality 1080p
episode=
launcher() { cat | sed -n '2p'; }
status_msg() { :; }
play() { return 1; }
change_quality_interactive || true
printf '%s|%s|%s|%s\n' \
  "$quality" "$replay" "$selected_height" "${episode:-}"
""",
            "sanitize_visible_text",
            "build_quality_options",
            "quality_option_count",
            "quality_menu_rows",
            "quality_option_for_request",
            "select_quality",
            "snapshot_stream_state",
            "restore_stream_state",
            "change_quality_interactive",
        )
        self.assertEqual(
            result.stdout.strip(),
            "1080p|https://media.invalid/current.m3u8?token=current|1080|",
        )

    def test_quality_change_records_history_and_library_only_once(self):
        result = self.run_shell(
            self.selector_defaults()
            + self.state_defaults()
            + """
links='1080p >https://media.invalid/1080.m3u8
720p >https://media.invalid/720.m3u8'
build_quality_options
select_quality 1080p
episode=
history=0
library=0
playback_succeeded=1
id=fixture
ep_no=3
sub_lang=es
mode=sub
update_history() { history=$((history + 1)); }
library_record_progress() { library=$((library + 1)); }
record_playback_success
launcher() { cat | sed -n '2p'; }
status_msg() { :; }
play() {
  playback_succeeded=1
  record_playback_success
  replay="$episode"
  episode=
}
change_quality_interactive
printf '%s|%s\n' "$history" "$library"
""",
            "sanitize_visible_text",
            "build_quality_options",
            "quality_option_count",
            "quality_menu_rows",
            "quality_option_for_request",
            "select_quality",
            "record_playback_success",
            "snapshot_stream_state",
            "restore_stream_state",
            "change_quality_interactive",
        )
        self.assertEqual(result.stdout.strip(), "1|1")

    def test_fzf_rofi_and_dmenu_receive_only_safe_presentations(self):
        for menu_mode, command in ((0, "fzf"), (1, "rofi"), (2, "dmenu")):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                menu_log = pathlib.Path(tmp) / command
                body = (
                    self.selector_defaults()
                    + """
links='1080p >https://media.invalid/1080.m3u8?token=one
720p >https://media.invalid/720.m3u8?signature=two'
build_quality_options
launcher_header=
launcher_preview_image=
launcher_preview_file=
ui_fzf_colors=
external_menu_args=
use_external_menu="$MENU_MODE"
fzf() { cat >"$MENU_LOG"; sed -n '1p' "$MENU_LOG"; }
rofi() { cat >"$MENU_LOG"; sed -n '1p' "$MENU_LOG"; }
dmenu() { cat >"$MENU_LOG"; sed -n '1p' "$MENU_LOG"; }
quality_menu_rows | launcher "" "quality"
"""
                )
                result = self.run_shell(
                    body,
                    "external_menu",
                    "fzf_command",
                    "launcher",
                    "build_quality_options",
                    "quality_menu_rows",
                    env={
                        "MENU_MODE": str(menu_mode),
                        "MENU_LOG": str(menu_log),
                    },
                )
                visible = menu_log.read_text(encoding="utf-8")
                self.assertTrue(result.stdout.strip())
                self.assertIn("1080p", visible)
                self.assertNotIn("https://", visible)
                self.assertNotIn("token", visible)
                self.assertNotIn("signature", visible)


if __name__ == "__main__":
    unittest.main()
