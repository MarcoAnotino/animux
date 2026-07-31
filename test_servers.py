import io
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from unittest.mock import Mock, patch

import extractor as extractor_cli
from extractors import AnimeExtractor, SourceCandidate
from extractors.base import BaseAnimeExtractor, ServerCandidate, _safe_url
from extractors.gogoanime import GogoanimeExtractor


ROOT = pathlib.Path(__file__).resolve().parent
ANIMUX = ROOT / "animux"


class FakeAnimeFLV(BaseAnimeExtractor):
    site_name = "animeflv"
    supports_dub = True
    embeds = [
        "https://voe.sx/e/abc?token=secret",
        "https://mega.nz/embed/xyz#private",
        "https://www.mp4upload.com/embed-file.html",
    ]
    fail = set()
    context_calls = 0
    disappear_after_first = False
    calls = []

    def search(self, title, dub=False):
        self.calls.append(("search", title, dub))
        return [{
            "id": "animeflv:https://animeflv.invalid/anime/frieren",
            "title": title,
            "total_episodes": 12,
            "extractor": self.site_name,
        }]

    def list_episodes(self, title_or_id, dub=False):
        return ["1"]

    def get_episode(self, title_or_id, episode, dub=False):
        self.calls.append(("auto", title_or_id, episode, dub))
        return {
            "url": "https://media.invalid/automatic.m3u8",
            "referer": "https://episode.invalid/1",
            "extractor": self.site_name,
        }

    def _episode_server_context(self, title_or_id, episode, dub=False):
        type(self).context_calls += 1
        embeds = list(type(self).embeds)
        if self.disappear_after_first and self.context_calls > 1:
            embeds = embeds[1:]
        return {
            "episode_url": "https://episode.invalid/1?session=hidden",
            "iframe_urls": embeds,
        }

    def _resolve_server_candidate(self, candidate, context):
        self.calls.append(("resolve", candidate.candidate_id))
        if candidate.server_id in self.fail:
            raise RuntimeError("fixture server offline")
        return replace(
            candidate,
            direct_url=f"https://media.invalid/{candidate.server_id}.m3u8",
            referer=candidate.iframe_url,
            format_id=f"fixture-{candidate.server_id}",
            ext="ts",
            protocol="m3u8_native",
            status="resolved",
        )


class FakeAnimeFenix(FakeAnimeFLV):
    site_name = "animefenix"
    supports_dub = False
    embeds = ["https://voe.sx/e/fallback"]
    fail = set()
    context_calls = 0
    disappear_after_first = False
    calls = []

    def search(self, title, dub=False):
        self.calls.append(("search", title, dub))
        return [{
            "id": "animefenix:https://animefenix.invalid/frieren",
            "title": title,
            "total_episodes": 12,
            "extractor": self.site_name,
        }]


class ServerCandidateTests(unittest.TestCase):
    def setUp(self):
        FakeAnimeFLV.fail = set()
        FakeAnimeFLV.context_calls = 0
        FakeAnimeFLV.disappear_after_first = False
        FakeAnimeFLV.calls = []
        FakeAnimeFenix.fail = set()
        FakeAnimeFenix.context_calls = 0
        FakeAnimeFenix.calls = []

    def test_enumeration_has_stable_readable_labels_and_unresolved_urls(self):
        candidates = FakeAnimeFLV().list_episode_servers("id", "1")
        self.assertEqual(
            [item.server_id for item in candidates],
            ["voe", "mega", "mp4upload"],
        )
        self.assertEqual(
            [item.server_label for item in candidates],
            ["Voe", "Mega", "MP4Upload"],
        )
        self.assertTrue(all(not item.direct_url for item in candidates))
        self.assertEqual(candidates[0].candidate_id, "animeflv:voe")

    def test_public_protocol_contains_no_urls_or_tokens(self):
        line = "\t".join(
            FakeAnimeFLV().list_episode_servers("id", "1")[0].public_fields()
        )
        self.assertNotIn("https://", line)
        self.assertNotIn("secret", line)
        self.assertEqual(_safe_url("https://x.invalid/a?token=secret#key"),
                         "https://x.invalid/a")

    def test_selected_server_is_resolved_without_resolving_others(self):
        result = FakeAnimeFLV().resolve_episode_server(
            "id", "1", "animeflv:mega"
        )
        self.assertEqual(result["server_id"], "mega")
        self.assertEqual(result["url"], "https://media.invalid/mega.m3u8")
        self.assertEqual(FakeAnimeFLV.calls, [("resolve", "animeflv:mega")])

    def test_auto_remains_the_default_get_episode_path(self):
        result = AnimeExtractor((FakeAnimeFLV,)).get_episode(
            "animeflv:id", "1", title="Frieren"
        )
        self.assertEqual(result["url"], "https://media.invalid/automatic.m3u8")
        self.assertEqual(FakeAnimeFLV.calls[0][0], "auto")

    def test_manual_failure_does_not_fall_back_silently(self):
        FakeAnimeFLV.fail = {"voe"}
        with self.assertRaisesRegex(RuntimeError, "seleccionado falló"):
            AnimeExtractor((FakeAnimeFLV, FakeAnimeFenix)).get_episode(
                "animeflv:id",
                "1",
                title="Frieren",
                server="animeflv:voe",
            )
        self.assertFalse(
            any(call[0] == "resolve" for call in FakeAnimeFenix.calls)
        )

    def test_manual_server_never_runs_stability_probe(self):
        with patch(
            "extractors.choose_stable_stream",
            side_effect=AssertionError("probe must not run"),
        ):
            result = AnimeExtractor((FakeAnimeFLV,)).get_episode(
                "animeflv:id",
                "1",
                title="Frieren",
                server="animeflv:voe",
                stream_profile="stable",
            )
        self.assertEqual(result["candidate_id"], "animeflv:voe")

    def test_nonexistent_selection_reports_available_candidates(self):
        with self.assertRaisesRegex(ValueError, "animeflv:voe"):
            AnimeExtractor((FakeAnimeFLV,)).get_episode(
                "animeflv:id", "1", title="Frieren", server="missing"
            )

    def test_server_disappearing_before_resolution_is_recoverable(self):
        FakeAnimeFLV.disappear_after_first = True
        with self.assertRaisesRegex(RuntimeError, "seleccionado falló"):
            AnimeExtractor((FakeAnimeFLV,)).get_episode(
                "animeflv:id",
                "1",
                title="Frieren",
                server="animeflv:voe",
            )

    def test_source_listing_uses_existing_fallback_order(self):
        class EmptyAnimeFLV(FakeAnimeFLV):
            def _episode_server_context(self, *args, **kwargs):
                raise RuntimeError("offline")

        with self.assertRaisesRegex(RuntimeError, "animeflv"):
            AnimeExtractor(
                (EmptyAnimeFLV, FakeAnimeFenix)
            ).list_episode_servers("animeflv:id", "1", title="Frieren")

    def test_auto_iframe_resolution_keeps_first_valid_winner(self):
        demo = FakeAnimeFLV()

        def process(url, base, index):
            if "mega.nz" in url:
                return "https://media.invalid/winner.m3u8", url
            return None, None

        demo._process_single_iframe = process
        url, iframe = demo._extract_video_from_iframes(
            FakeAnimeFLV.embeds[:2], "https://episode.invalid/1"
        )
        self.assertEqual(url, "https://media.invalid/winner.m3u8")
        self.assertIn("mega.nz", iframe)

    def test_pending_futures_are_cancelled_and_workers_are_joined(self):
        demo = FakeAnimeFLV()
        operations_after_cancel = []

        def process(url, base, index, cancel_event=None):
            if "voe" in url:
                return "https://media.invalid/fast.m3u8", url
            cancel_event.wait(1)
            if not cancel_event.is_set():
                operations_after_cancel.append(url)
            return None, None

        demo._process_single_iframe = process
        before = {
            thread.ident for thread in threading.enumerate()
            if thread.name.startswith("ThreadPoolExecutor")
        }
        for _ in range(10):
            result = demo._extract_video_from_iframes(
                FakeAnimeFLV.embeds[:2], "https://episode.invalid/1"
            )
            self.assertEqual(result[0], "https://media.invalid/fast.m3u8")
        after = {
            thread.ident for thread in threading.enumerate()
            if thread.name.startswith("ThreadPoolExecutor")
        }
        self.assertEqual(operations_after_cancel, [])
        self.assertEqual(after, before)

    def test_duplicate_server_ids_are_stable_across_order_and_token_changes(self):
        demo = FakeAnimeFLV()
        first = [
            "https://voe.sx/e/alpha?token=one",
            "https://voe.sx/e/beta?token=two",
        ]
        second = [
            "https://voe.sx/e/beta?token=changed",
            "https://voe.sx/e/alpha?token=changed",
        ]
        ids_one = {
            item.iframe_url.split("/e/")[1].split("?")[0]: item.candidate_id
            for item in demo._server_candidates(
                first, "https://episode.invalid/1"
            )
        }
        ids_two = {
            item.iframe_url.split("/e/")[1].split("?")[0]: item.candidate_id
            for item in demo._server_candidates(
                second, "https://episode.invalid/1"
            )
        }
        self.assertEqual(ids_one, ids_two)
        self.assertNotEqual(ids_one["alpha"], ids_one["beta"])

    def test_same_embed_with_changed_query_keeps_id_and_is_deduplicated(self):
        demo = FakeAnimeFLV()
        one = demo._server_candidates(
            ["https://voe.sx/e/alpha?token=one"],
            "https://episode.invalid/1",
        )
        two = demo._server_candidates(
            [
                "https://voe.sx/e/alpha?token=two",
                "https://voe.sx/e/alpha?token=three",
            ],
            "https://episode.invalid/1",
        )
        self.assertEqual(one[0].candidate_id, two[0].candidate_id)
        self.assertEqual(len(two), 1)

    def test_duplicate_voe_selection_survives_reordering(self):
        class ReorderedVoe(FakeAnimeFLV):
            contexts = 0

            def _episode_server_context(self, *args, **kwargs):
                type(self).contexts += 1
                embeds = [
                    "https://voe.sx/e/alpha?token=one",
                    "https://voe.sx/e/beta?token=two",
                ]
                if type(self).contexts > 1:
                    embeds.reverse()
                return {
                    "episode_url": "https://episode.invalid/1",
                    "iframe_urls": embeds,
                }

        demo = ReorderedVoe()
        candidates = demo.list_episode_servers("id", "1")
        beta = next(
            item for item in candidates if "/beta" in item.iframe_url
        )
        result = demo.resolve_episode_server(
            "id", "1", beta.candidate_id
        )
        self.assertEqual(result["candidate_id"], beta.candidate_id)
        self.assertEqual(
            ReorderedVoe.calls[-1], ("resolve", beta.candidate_id)
        )

    def test_duplicate_voe_disappearance_is_recoverable(self):
        class DisappearingVoe(FakeAnimeFLV):
            contexts = 0

            def _episode_server_context(self, *args, **kwargs):
                type(self).contexts += 1
                embeds = [
                    "https://voe.sx/e/alpha?token=one",
                    "https://voe.sx/e/beta?token=two",
                ]
                if type(self).contexts > 1:
                    embeds = embeds[:1]
                return {
                    "episode_url": "https://episode.invalid/1",
                    "iframe_urls": embeds,
                }

        demo = DisappearingVoe()
        beta = next(
            item
            for item in demo.list_episode_servers("id", "1")
            if "/beta" in item.iframe_url
        )
        with self.assertRaisesRegex(ValueError, "no disponible"):
            demo.resolve_episode_server("id", "1", beta.candidate_id)

    def test_simple_server_is_rejected_when_ambiguous_across_sources(self):
        with self.assertRaisesRegex(ValueError, "IDs cualificados"):
            AnimeExtractor(
                (FakeAnimeFLV, FakeAnimeFenix)
            ).resolve_episode_server(
                "Frieren", "1", "voe", title="Frieren"
            )

    def test_legacy_gogoanime_by_embed_branch_remains_complete(self):
        extractor = GogoanimeExtractor()
        extractor._download_webpage = Mock(return_value="""
            <div class="servers">
              <li class="player-type-link"
                  data-type="embed"
                  data-plain-url="https://voe.sx/e/fixture">Voe</li>
            </div>
        """)
        extractor._extract_video_from_iframes = Mock(return_value=(
            "https://media.invalid/gogo.m3u8",
            "https://voe.sx/e/fixture",
        ))
        result = extractor.extract(
            "https://gogoanime.by/frieren-episode-1"
        )
        self.assertEqual(
            result["formats"][0]["url"],
            "https://media.invalid/gogo.m3u8",
        )


class HelperProtocolTests(unittest.TestCase):
    class FakeOrchestrator:
        def __init__(self):
            self.server = None
            self.source = None

        def get_episode(self, *args, **kwargs):
            self.server = kwargs.get("server")
            self.source = kwargs.get("source")
            result = {
                "url": "https://media.invalid/video.m3u8",
                "referer": "https://episode.invalid/1",
                "extractor": "animeflv",
            }
            if self.server != "auto":
                result.update({
                    "candidate_id": "animeflv:voe",
                    "server_id": "voe",
                    "server_label": "Voe",
                    "source": "animeflv",
                })
            return result

        def list_episode_servers(self, *args, **kwargs):
            return [ServerCandidate(
                candidate_id="animeflv:voe",
                source="animeflv",
                server_id="voe",
                server_label="Voe",
                iframe_url="https://voe.invalid/embed?token=secret",
                priority=1,
            )]

        def list_episode_sources(self, *args, **kwargs):
            return [SourceCandidate(
                source_id="animeflv",
                source_label="AnimeFLV",
                anime_id="animeflv:https://private.invalid/frieren",
                anime_title="Frieren",
                episode="3",
                available=True,
                server_count=2,
                status="available",
            )]

    def run_main(self, argv):
        fake = self.FakeOrchestrator()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.object(extractor_cli, "AnimeExtractor", return_value=fake):
            with patch.object(sys, "argv", ["extractor.py", *argv]):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    status = extractor_cli.main()
        return status, stdout.getvalue(), stderr.getvalue(), fake

    def test_legacy_episode_output_is_unchanged_without_server_option(self):
        status, stdout, stderr, fake = self.run_main(
            ["episode", "--lang", "es", "id", "1", "L'été de Frieren"]
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            stdout,
            "best >https://media.invalid/video.m3u8\n"
            "referer >https://episode.invalid/1\n",
        )
        self.assertEqual(stderr, "extractor >animeflv\n")
        self.assertEqual(fake.server, "auto")

    def test_servers_command_is_sanitized_tsv(self):
        status, stdout, stderr, _ = self.run_main(
            ["servers", "--lang", "es", "id", "1", "Título d'Ánime"]
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            stdout,
            "animeflv:voe\tvoe\tVoe\tanimeflv\tavailable\t1\n",
        )
        self.assertEqual(stderr, "")
        self.assertNotIn("token", stdout)

    def test_manual_episode_emits_opt_in_server_metadata(self):
        status, stdout, _, fake = self.run_main(
            ["episode", "--server", "voe", "id", "1", "日本語 title"]
        )
        self.assertEqual(status, 0)
        self.assertIn("candidate_id >animeflv:voe\n", stdout)
        self.assertEqual(fake.server, "voe")

    def test_sources_command_is_sanitized_and_separates_source_from_server(self):
        status, stdout, stderr, _ = self.run_main(
            ["sources", "--lang", "es", "id", "3", "Frieren"]
        )
        self.assertEqual(status, 0)
        self.assertEqual(
            stdout,
            "animeflv\tAnimeFLV\tFrieren\t3\t1\tavailable\t2\t\n",
        )
        self.assertEqual(stderr, "")
        self.assertNotIn("private.invalid", stdout)

    def test_episode_source_option_is_forwarded_independently(self):
        status, stdout, _, fake = self.run_main(
            [
                "episode",
                "--source",
                "animeflv",
                "--server",
                "animeflv:voe",
                "id",
                "3",
                "Frieren",
            ]
        )
        self.assertEqual(status, 0)
        self.assertEqual(fake.source, "animeflv")
        self.assertEqual(fake.server, "animeflv:voe")
        self.assertIn("source >animeflv", stdout)

    def test_invalid_server_id_is_rejected(self):
        status, _, stderr, _ = self.run_main(
            ["episode", "--server", "$(bad)", "id", "1"]
        )
        self.assertEqual(status, 1)
        self.assertIn("identificador de servidor válido", stderr)


class ShellPlaybackStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ANIMUX.read_text(encoding="utf-8")

    def shell_function(self, name, next_name):
        start = self.source.index(f"{name}() {{")
        end = self.source.index(f"\n{next_name}() {{", start)
        return self.source[start:end] + "\n"

    def run_shell(self, functions, body):
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        result = subprocess.run(
            ["sh", "-c", functions + "\n" + body],
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        return result.stdout.strip()

    def test_reset_clears_stream_state_but_preserves_episode_context(self):
        reset = self.shell_function(
            "reset_stream_state", "record_playback_success"
        )
        output = self.run_shell(
            reset,
            """
episode=url; replay=old; result=row; links=rows; refr_flag=ref
provider_referrer=p; provider_ext=e; provider_extractor=x
provider_episode_url=pe; provider_series_url=ps; selected_format_id=f
current_candidate_id=c; current_server_id=s; current_server_label=l
current_server_source=src; stream_output=o; stream_error=err
ep_no=3; title=Frieren; id=animeflv:id; sub_lang=es; mode=sub; quality=720p
reset_stream_state
printf '%s|%s|%s|%s|%s|%s|%s|%s\\n' \
  "$episode" "$replay" "$links" "$ep_no" "$title" "$sub_lang" "$mode" "$quality"
""",
        )
        self.assertEqual(output, "|||3|Frieren|es|sub|720p")

    def test_history_and_library_are_recorded_once_per_episode(self):
        record = self.shell_function(
            "record_playback_success", "play_episode"
        )
        output = self.run_shell(
            record,
            """
history=0; library=0
update_history() { history=$((history + 1)); }
library_record_progress() { library=$((library + 1)); }
playback_succeeded=1; id=id; ep_no=3; sub_lang=es; mode=sub
record_playback_success
record_playback_success
ep_no=4
record_playback_success
printf '%s|%s\\n' "$history" "$library"
""",
        )
        self.assertEqual(output, "2|2")

    def test_history_failure_prevents_library_update_and_success_marker(self):
        record = self.shell_function(
            "record_playback_success", "play_episode"
        )
        output = self.run_shell(
            record,
            """
library=0
update_history() { return 1; }
library_record_progress() { library=$((library + 1)); }
playback_succeeded=1; id=id; ep_no=3; sub_lang=es; mode=sub
record_playback_success || true
printf '%s|%s\n' "$library" "${last_recorded_playback_key:-}"
""",
        )
        self.assertEqual(output, "0|")

    def test_library_failure_does_not_mark_episode_as_fully_recorded(self):
        record = self.shell_function(
            "record_playback_success", "play_episode"
        )
        output = self.run_shell(
            record,
            """
history=0
update_history() { history=$((history + 1)); }
library_record_progress() { return 1; }
playback_succeeded=1; id=id; ep_no=3; sub_lang=es; mode=sub
record_playback_success || true
printf '%s|%s\n' "$history" "${last_recorded_playback_key:-}"
""",
        )
        self.assertEqual(output, "1|")

    def test_playback_failures_never_record_progress(self):
        play_episode = self.shell_function("play_episode", "play")
        scenarios = {
            "resolution": """
episode=
get_episode_url() { return 1; }
player_function=debug
""",
            "missing-player": """
episode=https://media.invalid/video
player_function=definitely-not-an-animux-player
""",
            "attached-error": """
episode=https://media.invalid/video
mpv_fixture() { return 7; }
player_function=mpv_fixture
no_detach=1
""",
            "download-error": """
episode=https://media.invalid/video
download() { return 9; }
player_function=download
""",
            "web-player-error": """
episode=https://media.invalid/video
player_function=debug
animux_should_use_web_player() { return 0; }
animux_start_web_player_server() { return 1; }
""",
        }
        common = """
history=0; library=0
status_msg() { :; }
animux_should_use_web_player() { return 1; }
animux_debug_enabled() { return 1; }
player_label() { printf fixture; }
record_playback_success() { history=$((history + 1)); library=$((library + 1)); }
skip_intro=0; log_episode=0; no_detach=0; exit_after_play=0
stream_player_options=; skip_flag=; refr_flag=; allanime_title=Fixture
ep_no=3; links=; provider_extractor=; selected_format_id=; provider_ext=
use_external_menu=0; range=
"""
        for name, setup in scenarios.items():
            with self.subTest(scenario=name):
                output = self.run_shell(
                    play_episode,
                    common
                    + setup
                    + """
play_episode >/dev/null 2>&1 || true
printf '%s|%s\n' "$history" "$library"
""",
                )
                self.assertEqual(output, "0|0")

    def test_playback_menu_uses_launcher_and_exposes_server_recovery(self):
        playback = self.source.split("playback_loop() {", 1)[1].split(
            "# MAIN", 1
        )[0]
        self.assertIn("change source", playback)
        self.assertIn("change server", playback)
        self.assertIn("retry current source", playback)
        self.assertIn("return to automatic source", playback)
        self.assertIn("change_source_interactive", playback)
        self.assertIn("change_server_interactive", playback)
        self.assertIn('active_server="$configured_server"', playback)
        self.assertIn("launcher", self.source)
        self.assertIn("external_menu", self.source)

    def test_quality_next_previous_and_replay_paths_remain_present(self):
        playback = self.source.split("playback_loop() {", 1)[1].split(
            "# MAIN", 1
        )[0]
        for action in (
            "next",
            "replay",
            "previous",
            "change quality",
        ):
            self.assertIn(action, playback)
        self.assertIn('episode="$replay"', playback)
        self.assertIn("change_quality_interactive", playback)

    def test_new_episode_restores_configured_server_strategy(self):
        playback = self.source.split("playback_loop() {", 1)[1].split(
            "# MAIN", 1
        )[0]
        self.assertGreaterEqual(
            playback.count('active_server="$configured_server"'), 3
        )
        self.assertIn("reset_stream_state", playback)

    def test_single_server_and_escape_paths_do_not_apply_a_change(self):
        change = self.source.split("change_server_interactive() {", 1)[1].split(
            "\nplayback_loop() {", 1
        )[0]
        self.assertIn('"$_animux_server_count" -le 1', change)
        self.assertIn("Use change source to try another site", change)
        self.assertIn('"$_animux_server_rc" -eq 130', change)
        self.assertIn("return 0", change)

    def test_public_and_legacy_server_configuration_are_wired(self):
        self.assertIn(
            'configured_server="${ANIMUX_SERVER:-${ANI_CLI_SERVER:-auto}}"',
            self.source,
        )
        self.assertIn("-P | --provider)", self.source)
        stream = self.source.split("python_extractor_stream() {", 1)[1].split(
            "\nlist_current_episode_sources_uncached() {", 1
        )[0]
        self.assertIn('[ "$active_server" != "auto" ]', stream)
        self.assertIn('[ "$active_source" != "auto" ]', stream)
        self.assertIn('--server "$active_server"', stream)
        env_bridge = self.source.split("# Metadata cache.", 1)[0]
        self.assertNotIn("eval ", env_bridge)
        self.assertIn(
            'ANI_CLI_SERVER="$ANIMUX_SERVER"', env_bridge
        )

    def test_doctor_is_local_and_available_in_help(self):
        doctor = self.source.split("doctor_info() {", 1)[1].split(
            "\nhelp_info() {", 1
        )[0]
        self.assertNotIn("https://", doctor)
        self.assertNotIn("get_episode_url", doctor)
        with tempfile.TemporaryDirectory() as tempdir:
            with subprocess.Popen(
                [str(ANIMUX), "--doctor"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={
                    **os.environ,
                    "ANIMUX_PLAYER": "debug",
                    "XDG_STATE_HOME": str(pathlib.Path(tempdir) / "state"),
                    "XDG_CACHE_HOME": str(pathlib.Path(tempdir) / "cache"),
                },
            ) as process:
                stdout, _ = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0)
            self.assertIn("Doctor result: ready", stdout)
            self.assertFalse((pathlib.Path(tempdir) / "state").exists())
            self.assertFalse((pathlib.Path(tempdir) / "cache").exists())

    def test_stream_urls_are_not_routed_through_metadata_cache(self):
        playback = self.source.split("get_episode_url() {", 1)[1].split(
            "# search the query", 1
        )[0]
        self.assertNotIn("cache_get_or_run", playback)
        self.assertNotIn("cache_write", playback)

    def test_allanime_manual_source_switch_is_explicit_and_preserves_context(self):
        get_episode = self.shell_function(
            "get_episode_url", "search_anime_uncached"
        )
        output = self.run_shell(
            get_episode,
            """
status_msg() { printf 'status:%s\n' "$*"; }
clean_display_title() { printf '%s' "$1"; }
python_extractor_stream() {
  printf 'call:%s|%s|%s|%s|%s|%s\n' \
    "$1" "$2" "$3" "$ep_no" "$mode" "$quality"
  current_matched_title='Frieren Season 2'
  current_source_label='AnimeFLV'
  return 0
}
active_source=animeflv
active_server=auto
provider=allanime
id=opaque-allanime-id
title='Frieren Season 2'
ep_no=3
sub_lang=es
mode=sub
quality=720p
get_episode_url
""",
        )
        self.assertIn(
            "status:Using fallback source animeflv for episode 3",
            output,
        )
        self.assertIn(
            "call:opaque-allanime-id|es|Frieren Season 2|3|sub|720p",
            output,
        )
        self.assertIn(
            "status:Matched on AnimeFLV: Frieren Season 2",
            output,
        )


if __name__ == "__main__":
    unittest.main()
