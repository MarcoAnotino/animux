
import os
import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ANIMUX = ROOT / "animux"


class ShellHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = ANIMUX.read_text(encoding="utf-8")
        cls.positions = [
            (m.start(), m.group(1))
            for m in re.finditer(
                r"^([A-Za-z_][A-Za-z0-9_]*)\(\) \{",
                cls.source,
                re.MULTILINE,
            )
        ]

    def function(self, name):
        start = next(pos for pos, item in self.positions if item == name)
        end = next((pos for pos, _ in self.positions if pos > start), len(self.source))
        return self.source[start:end]

    def functions(self, *names):
        return "\n".join(self.function(name) for name in names)

    def run_shell(self, script):
        result = subprocess.run(
            ["sh", "-c", script],
            text=True,
            capture_output=True,
            env={**os.environ, "LC_ALL": "C"},
            check=True,
        )
        return result.stdout


class EnglishProviderTests(ShellHarness):
    def test_auto_english_uses_python_anidb_without_changing_spanish(self):
        output = self.run_shell(
            self.function("resolve_provider")
            + '''
provider=auto
sub_lang=en
printf 'en=%s\n' "$(resolve_provider)"
provider=auto
sub_lang=es
printf 'es=%s\n' "$(resolve_provider)"
'''
        )
        self.assertEqual(output, "en=python-extractor\nes=python-extractor\n")

    def test_mkissa_endpoints_and_dynamic_signature_are_current(self):
        self.assertIn('allanime_refr="https://mkissa.to"', self.source)
        self.assertIn('allanime_api="https://api.mkissa.net"', self.source)
        self.assertIn('allanime_cdn="https://cdn.mkissa.net/all/mk/_app/immutable"', self.source)
        self.assertIn('f4662f4b7510b26795dd53ef824a0bf1740fbbc5d1273fab18222ac831bca8d0', self.source)
        self.assertIn('aaReq', self.function("mkissa_resolve_episode"))

    def test_mkissa_search_keeps_sub_and_dub_separate(self):
        funcs = self.functions("mkissa_search")
        payload = '[{"_id":"sub-id","name":"Solo Leveling","availableEpisodes":{"sub":12,"dub":0}},{"_id":"dub-id","name":"Solo Leveling (Dub)","availableEpisodes":{"sub":0,"dub":12}}]'
        harness = """
mkissa_graphql_post() {
  printf '%s' '{"data":{"shows":{"edges":PAYLOAD}}}'
}
mode=MODE
mkissa_search 'solo+leveling'
"""
        sub = self.run_shell(funcs + harness.replace('PAYLOAD', payload).replace('MODE','sub'))
        dub = self.run_shell(funcs + harness.replace('PAYLOAD', payload).replace('MODE','dub'))
        self.assertIn('sub-id\tSolo Leveling (12 episodes)', sub)
        self.assertNotIn('dub-id', sub)
        self.assertIn('dub-id\tSolo Leveling (Dub) (12 episodes)', dub)
        self.assertNotIn('sub-id', dub)

    def test_mkissa_episode_list_uses_selected_translation(self):
        funcs = self.functions("mkissa_episodes")
        harness = """
mkissa_graphql_post() {
  printf '%s' '{"data":{"show":{"availableEpisodesDetail":{"sub":[1,2,3],"dub":[1,2]}}}}'
}
mode=MODE
mkissa_episodes show-id
"""
        self.assertEqual(self.run_shell(funcs + harness.replace('MODE','sub')).strip().splitlines(), ['1','2','3'])
        self.assertEqual(self.run_shell(funcs + harness.replace('MODE','dub')).strip().splitlines(), ['1','2'])

    def test_mkissa_transport_prefers_ani_cli_curl_impersonate_then_cffi(self):
        body = self.function("mkissa_http_get")
        self.assertLess(body.index('find_animux_browser_curl'), body.index('find_animux_curl_cffi'))
        self.assertIn('--impersonate', body)
        self.assertIn('animux_cloudflare_body', body)

    def test_mkissa_crypto_has_python_and_botan_paths(self):
        backend = self.function("mkissa_crypto_backend")
        self.assertIn('cryptography.hazmat.primitives.ciphers.aead', backend)
        self.assertIn('find_animux_botan', backend)
        self.assertIn('AES-256/GCM', self.function('mkissa_get_aa_req'))
        self.assertIn('AESGCM', self.function('mkissa_get_aa_req'))

    def test_english_merged_catalog_cache_is_versioned_and_accepts_mixed_ids(self):
        body = self.function("search_anime")
        self.assertIn('catalog=english-v4', body)
        self.assertIn('[ "$provider" = "allanime" ]', body)
        self.assertIn('cache_write "$_animux_cache_file" "$_animux_cache_output"', body)

    def test_anidb_search_parser_keeps_existing_result_protocol(self):
        output = self.run_shell(
            self.functions("anidb_parse_search_payload", "anidb_search")
            + '''
anidb_http() {
  cat <<'EOF'
<html><a href="/anime/solo-leveling-4883"><img alt="Solo Leveling"></a></html>
EOF
}
anidb_search 'solo+leveling'
'''
        )
        self.assertEqual(output.strip(), "anidb:solo-leveling-4883\tSolo Leveling")

    def test_anidb_episode_parser(self):
        output = self.run_shell(
            self.function("anidb_episode_maps")
            + '''
anidb_http() {
  printf '%s' '[{"id":991,"number":1},{"id":992,"number":2}]'
}
anidb_episode_maps anidb:solo-leveling-4883
'''
        )
        self.assertEqual(output.strip().splitlines(), ["991\t1", "992\t2"])

    def test_anidb_uses_japanese_audio_for_sub_and_english_for_dub(self):
        body = self.function("anidb_stream_links")
        self.assertIn('_animux_anidb_language="jpn"', body)
        self.assertIn('[ "$mode" = "dub" ] && _animux_anidb_language="eng"', body)

    def test_anidb_resolves_sub_and_dub_to_real_hls(self):
        funcs = self.functions(
            "clean_display_title",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
            "anidb_episode_maps",
            "anidb_urljoin",
            "anidb_stream_links",
            "anidb_resolve_stream",
        )
        template = r'''
anidb_http() {{
  case "$1" in
    */episodes) printf '%s' '[{{"id":991,"number":1}}]' ;;
    */languages) printf '%s' '[{{"language":"jpn","embed_url":"https:\/\/embed.example\/sub"}},{{"language":"eng","embed_url":"https:\/\/embed.example\/dub"}}]' ;;
    https://embed.example/sub) printf "%s" "file: 'https://cdn.example/sub/master.m3u8'" ;;
    https://embed.example/dub) printf "%s" "file: 'https://cdn.example/dub/master.m3u8'" ;;
    https://cdn.example/sub/master.m3u8) printf '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1920x1080\nhttps://cdn.example/sub/1080.m3u8\n' ;;
    https://cdn.example/dub/master.m3u8) printf '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1920x1080\nhttps://cdn.example/dub/1080.m3u8\n' ;;
    *) return 1 ;;
  esac
}}
id=anidb:solo-leveling-4883
ep_no=1
mode={mode}
title='Solo Leveling'
quality=best
player_function=debug
provider_referrer=''
provider_ext=''
provider_protocol=''
links=''
quality_options=''
anidb_resolve_stream
printf '%s|%s|%s' "$episode" "$provider_extractor" "$provider_protocol"
'''
        for mode, expected in (("sub", "/sub/1080.m3u8"), ("dub", "/dub/1080.m3u8")):
            with self.subTest(mode=mode):
                output = self.run_shell(funcs + template.format(mode=mode))
                self.assertIn(expected, output)
                self.assertTrue(output.endswith("|anidb|m3u8_native"))


    def test_anidb_search_falls_back_to_suggestions_json(self):
        output = self.run_shell(
            self.functions("anidb_parse_search_payload", "anidb_search")
            + r'''
anidb_http() {
  case "$1" in
    *browse*) printf '%s' '<html><body>No matching anchors</body></html>' ;;
    *suggestions*) printf '%s' '{"results":[{"title":"Solo Leveling","url":"/anime/solo-leveling-4883"}]}' ;;
  esac
}
anidb_search 'solo leveling'
'''
        )
        self.assertEqual(output.strip(), "anidb:solo-leveling-4883\tSolo Leveling")

    def test_anidb_resolves_relative_hls_variants(self):
        funcs = self.functions(
            "clean_display_title",
            "build_quality_options",
            "quality_option_for_request",
            "select_quality",
            "anidb_episode_maps",
            "anidb_urljoin",
            "anidb_stream_links",
            "anidb_resolve_stream",
        )
        output = self.run_shell(
            funcs
            + r'''
anidb_http() {
  case "$1" in
    */episodes) printf '%s' '[{"id":991,"number":1}]' ;;
    */languages) printf '%s' '[{"language":"jpn","embed_url":"https:\/\/embed.example\/sub\/index.html"}]' ;;
    https://embed.example/sub/index.html) printf "%s" "file: 'master.m3u8'" ;;
    https://embed.example/sub/master.m3u8) printf '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1280x720\n720/index.m3u8\n' ;;
    *) return 1 ;;
  esac
}
id=anidb:solo-leveling-4883
ep_no=1
mode=sub
title='Solo Leveling'
quality=best
player_function=debug
provider_referrer=''
provider_ext=''
provider_protocol=''
links=''
quality_options=''
anidb_resolve_stream
printf '%s' "$episode"
'''
        )
        self.assertEqual(output.strip(), "https://embed.example/sub/720/index.m3u8")

    def test_curl_cffi_is_english_only_and_prints_body(self):
        body = self.function("anidb_http")
        self.assertIn("curl-cffi", self.function("find_animux_curl_cffi"))
        self.assertIn("--body", body)
        self.assertIn("--impersonate", body)
        self.assertNotIn("--quiet", body)

    def test_gogo_id_from_anidb_search_fallback_uses_python_extractor_directly(self):
        output = self.run_shell(
            self.function("get_episode_url")
            + r'''
status_msg() { :; }
clean_display_title() { printf '%s' "$1"; }
is_python_extractor_id() { case "$1" in gogoanime:*) return 0 ;; *) return 1 ;; esac; }
die() { return 99; }
python_extractor_stream() {
  episode='https://megaplay.buzz/stream/mal/52299/1/sub?autostart=true'
  provider_extractor=gogoanime
  selected_format_id=megaplay-direct
  provider_ext=html
  stream_output='ok'
  return 0
}
provider=anidb
id='gogoanime:https://gogoanime.or.at/anime/solo-leveling/'
active_source=auto
active_server=auto
sub_lang=en
mode=sub
title='Solo Leveling'
ep_no=1
animux_anime_extractor=/bin/true
recoverable_resolution=0
get_episode_url
printf '%s|%s|%s' "$episode" "$provider_extractor" "$selected_format_id"
'''
        )
        self.assertIn("megaplay.buzz/stream/", output)
        self.assertTrue(output.endswith("|gogoanime|megaplay-direct"))

    def test_megaplay_direct_is_routed_to_existing_web_player(self):
        script = self.function("animux_should_use_web_player") + r'''
provider_extractor=gogoanime
selected_format_id=megaplay-direct
provider_ext=html
episode='https://megaplay.buzz/stream/mal/52299/1/sub?autostart=true'
animux_should_use_web_player
printf '%s' "$?"
'''
        output = self.run_shell(script)
        self.assertEqual(output.strip(), "0")

    def test_anidb_fallback_cache_never_caches_gogo_as_anidb(self):
        body = self.function("search_anime")
        self.assertIn("grep -q '^anidb:'", body)

    def test_english_search_merge_prefers_exact_gogo_and_filters_partial_token_noise(self):
        funcs = self.function("merge_english_search_results")
        output = self.run_shell(
            funcs
            + r'''
mode=sub
mk="$(mktemp)"
gg="$(mktemp)"
cat >"$mk" <<'ROWS'
mk-s1	Solo Leveling (12 episodes)
mk-s2	Solo Leveling Season 2: Arise from the Shadow (13 episodes)
ROWS
cat >"$gg" <<'ROWS'
gogoanime:https://gogoanime.or.at/anime/solo-leveling-season-2-arise-from-the-shadow/	Solo Leveling Season 2: Arise from the Shadow (13 episodes)
gogoanime:https://gogoanime.or.at/anime/strongest-leveling/	Strongest Leveling (3 episodes)
gogoanime:https://gogoanime.or.at/anime/solo-camping-for-two/	Solo Camping for Two (24 episodes)
ROWS
merge_english_search_results 'solo leveling' "$mk" "$gg"
rm -f "$mk" "$gg"
'''
        )
        rows = output.strip().splitlines()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].startswith("mk-s1\tSolo Leveling"))
        self.assertTrue(rows[1].startswith("gogoanime:"))
        self.assertIn("Season 2", rows[1])
        self.assertNotIn("Strongest Leveling", output)
        self.assertNotIn("Solo Camping", output)

    def test_gogo_fallback_picker_never_crosses_seasons_or_related_titles(self):
        funcs = self.function("select_gogo_fallback_id")
        output = self.run_shell(
            funcs
            + r'''
mode=sub
f="$(mktemp)"
cat >"$f" <<'ROWS'
gogoanime:https://gogoanime.or.at/anime/solo-leveling-dub/	Solo Leveling (Dub) (12 episodes)
gogoanime:https://gogoanime.or.at/anime/solo-leveling-season-2-arise-from-the-shadow/	Solo Leveling Season 2: Arise from the Shadow (13 episodes)
gogoanime:https://gogoanime.or.at/anime/strongest-leveling/	Strongest Leveling (3 episodes)
ROWS
printf 's2=%s\n' "$(select_gogo_fallback_id 'Solo Leveling Season 2: Arise from the Shadow' "$f")"
printf 's1=%s\n' "$(select_gogo_fallback_id 'Solo Leveling' "$f")"
rm -f "$f"
'''
        )
        lines = dict(line.split("=", 1) for line in output.strip().splitlines())
        self.assertIn("season-2", lines["s2"])
        self.assertEqual(lines["s1"], "")

    def test_anidb_fallback_picker_is_exact_and_season_aware(self):
        funcs = self.function("select_anidb_fallback_id")
        output = self.run_shell(
            funcs
            + r'''
f="$(mktemp)"
cat >"$f" <<'ROWS'
anidb:solo-leveling-4883	Solo Leveling
anidb:solo-leveling-season-2-arise-from-the-shadow-4884	Solo Leveling Season 2: Arise from the Shadow
anidb:solo-leveling-how-to-get-stronger-4885	Solo Leveling: How to Get Stronger
ROWS
printf 's1=%s\n' "$(select_anidb_fallback_id 'Solo Leveling' "$f")"
printf 's2=%s\n' "$(select_anidb_fallback_id 'Solo Leveling Season 2: Arise from the Shadow' "$f")"
rm -f "$f"
'''
        )
        lines = dict(line.split("=", 1) for line in output.strip().splitlines())
        self.assertEqual(lines["s1"], "anidb:solo-leveling-4883")
        self.assertEqual(lines["s2"], "anidb:solo-leveling-season-2-arise-from-the-shadow-4884")

    def test_mkissa_playback_fallback_orders_exact_gogo_then_anidb_then_native_mkissa(self):
        body = self.function("get_episode_url")
        gogo = body.index("Reproduciendo la coincidencia exacta desde Gogoanime")
        anidb = body.index("MKissa catalog match; intentando reproducción con AniDB")
        mkissa = body.index("if mkissa_resolve_episode; then", anidb)
        self.assertLess(gogo, anidb)
        self.assertLess(anidb, mkissa)



class CoverLookupTests(ShellHarness):
    def test_cover_lookup_keeps_colons_and_has_independent_fallback(self):
        body = self.function("ui_fetch_cover_file")
        self.assertNotIn("sed 's/[[:space:]]*:[[:space:]].*$//'", body)
        self.assertIn("api.jikan.moe/v4/anime", body)
        self.assertIn("graphql.anilist.co", body)
        self.assertIn("limit=5", body)
        self.assertIn("cover-v2|$cover_query", body)

    def test_cover_matcher_can_select_a_synonym_instead_of_first_result(self):
        output = self.run_shell(
            self.function("cover_pick_anilist_url")
            + r'''
printf '%s' '{"data":{"Page":{"media":[{"title":{"romaji":"Wrong Show","english":null,"native":"Wrong"},"synonyms":[],"coverImage":{"extraLarge":"https://img.example/wrong.jpg"}},{"title":{"romaji":"Otomege Sekai wa Mob ni Kibishii Sekai desu","english":"Trapped in a Dating Sim","native":"乙女ゲー世界はモブに厳しい世界です"},"synonyms":["Otome Game Sekai wa Mob ni Kibishii Sekai desu"],"coverImage":{"extraLarge":"https://img.example/correct.jpg"}}]}}}' | cover_pick_anilist_url 'Otome Game Sekai wa Mob ni Kibishii Sekai desu'
'''
        )
        self.assertEqual(output.strip(), "https://img.example/correct.jpg")

    def test_cover_variants_remove_only_display_language_suffixes(self):
        output = self.run_shell(
            self.function("clean_display_title")
            + self.function("cover_title_variants")
            + '''
cover_title_variants 'Fate/stay night: Unlimited Blade Works (Dub)'
'''
        )
        rows = output.strip().splitlines()
        self.assertIn("Fate/stay night: Unlimited Blade Works (Dub)", rows)
        self.assertIn("Fate/stay night: Unlimited Blade Works", rows)


if __name__ == "__main__":
    unittest.main()


