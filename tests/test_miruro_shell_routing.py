import re
import unittest

from tests.test_shell_streaming_and_bridge import ShellHarness

ANIZONE_CASE = re.compile(r"(anizone:\*|\|\s*anizone\b|\banizone\s*\))")


class MiruroShellRoutingTests(ShellHarness):
    def test_cache_provider_for_miruro_ids(self):
        out = self.run_shell(self.functions("cache_provider_for_id") + "\ncache_provider_for_id miruro:abc; true")
        self.assertEqual(out, "miruro")

    def test_miruro_ids_route_to_english_python_extractor(self):
        out = self.run_shell(
            self.functions("route_provider_for_id")
            + '\nprovider=auto; sub_lang=es; route_provider_for_id miruro:abc; true;'
            ' printf "%s %s" "$provider" "$sub_lang"'
        )
        self.assertEqual(out, "python-extractor en")

    def test_miruro_ids_are_python_extractor_ids(self):
        out = self.run_shell(
            self.functions("is_python_extractor_id")
            + "\nis_python_extractor_id miruro:abc && echo yes;"
            " is_python_extractor_id https://miruro.cx/watch/abc/x?ep=1 && echo url; true"
        )
        self.assertEqual(out.split(), ["yes", "url"])

    def test_every_anizone_case_pattern_also_names_miruro(self):
        lines = [
            line for line in self.source.splitlines()
            if ANIZONE_CASE.search(line)
            # One-to-one mappings (anizone:*) printf anizone) get their own miruro line.
            and "printf '%s' anizone" not in line
        ]
        self.assertTrue(lines)
        for line in lines:
            self.assertIn("miruro", line, line)

    def test_english_label_lists_miruro_first(self):
        self.assertTrue("Miruro → AniZone → Gogoanime" in self.source)
        self.assertFalse('"AniZone → Gogoanime"' in self.source)


if __name__ == "__main__":
    unittest.main()
