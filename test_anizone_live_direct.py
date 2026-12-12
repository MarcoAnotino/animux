#!/usr/bin/env python3
"""
Prueba LIVE y DIRECTA del extractor AniZone.

IMPORTANTE:
- NO usa búsqueda de Animux.
- NO usa AniDB.
- NO usa Gogoanime.
- NO depende del transporte HTTP actual de AniZoneExtractor.
- Usa curl_cffi directamente para descargar AniZone.
- Luego entrega ese HTML al parser/extractor REAL de Animux.

Objetivo:
    1. Comprobar que podemos descargar AniZone.
    2. Comprobar que _episode_entries() entiende la ficha real.
    3. Comprobar list_episodes().
    4. Comprobar metadata.
    5. Comprobar extracción EN Sub.
    6. Comprobar extracción EN Dub.
    7. Comprobar extract(URL) directo.

Ejecutar desde la raíz de Animux:

    ANIMUX_ANIZONE_DEBUG=1 python3 test_anizone_live_direct.py -v

Requiere:

    python3 -m pip install curl_cffi
"""

import os
import re
import unittest
import urllib.parse

from extractor import AniZoneExtractor

try:
    from curl_cffi import requests as cffi_requests
except ImportError:
    cffi_requests = None


SERIES_SLUG = "eu8bdgty"
SERIES_ID = f"anizone:{SERIES_SLUG}"

SERIES_URL = f"https://anizone.to/anime/{SERIES_SLUG}"
EPISODE_1_URL = f"{SERIES_URL}/1"

BASE_URL = "https://anizone.to"


class TestAniZoneExtractorLiveDirect(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("ANIMUX_ANIZONE_DEBUG", "1")

        if cffi_requests is None:
            raise unittest.SkipTest(
                "Falta curl_cffi. Instálalo con:\n"
                "python3 -m pip install curl_cffi"
            )

        # Sesiones persistentes.
        # Es importante reutilizar cookies entre serie -> episodio.
        cls.sessions = {}

    def setUp(self):
        self.extractor = AniZoneExtractor()

        # IMPORTANTE:
        # Para esta prueba reemplazamos SOLAMENTE el transporte HTTP.
        #
        # Todo el parsing:
        #   _episode_entries
        #   _player_config
        #   get_episode
        #   extract
        #
        # sigue siendo el código REAL de AniZoneExtractor.
        self.extractor._download_webpage = self._direct_get

    @classmethod
    def _get_session(cls, profile):
        if profile not in cls.sessions:
            cls.sessions[profile] = cffi_requests.Session(
                impersonate=profile
            )

        return cls.sessions[profile]

    @classmethod
    def _direct_get(cls, url, referer=None):
        """
        Descarga AniZone directamente con curl_cffi.

        No considera /cdn-cgi/challenge-platform/ como bloqueo por sí solo.
        Cloudflare puede inyectar ese JS en HTML válido.
        """
        headers = {
            "Accept": (
                "text/html,application/xhtml+xml,"
                "application/xml;q=0.9,"
                "image/avif,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }
        if referer:
            headers["Referer"] = referer

        errors = []

        def looks_like_expected_page(body):
            body = body or ""
            path = urllib.parse.urlsplit(url).path.rstrip("/")

            m = re.fullmatch(r"/anime/([A-Za-z0-9_-]+)", path)
            if m:
                slug = m.group(1)
                pattern = (
                    r'href=["\\\'][^"\\\']*/anime/'
                    + re.escape(slug)
                    + r'/[A-Za-z0-9._-]+(?:[?#][^"\\\']*)?["\\\']'
                )
                episode_href = re.search(pattern, body, re.I)
                return bool(episode_href or ("Episodes" in body and slug in body))

            m = re.fullmatch(
                r"/anime/([A-Za-z0-9_-]+)/([A-Za-z0-9._-]+)",
                path,
            )
            if m:
                lowered = body.casefold()
                signals = (
                    "audio:",
                    "varyg",
                    "vidstackplayer",
                    "master.m3u8",
                    "softsub:",
                )
                return sum(1 for value in signals if value in lowered) >= 2

            return "<html" in body.casefold()

        for profile in ("chrome", "safari"):
            try:
                session = cls._get_session(profile)
                response = session.get(
                    url,
                    headers=headers,
                    timeout=20,
                    allow_redirects=True,
                )

                body = response.text or ""
                path = urllib.parse.urlsplit(url).path
                cf_mitigated = str(
                    response.headers.get("cf-mitigated") or ""
                ).casefold()

                print(
                    f"\\n[HTTP] {profile}"
                    f" status={response.status_code}"
                    f" bytes={len(body)}"
                    f" cf-mitigated={cf_mitigated or '-'}"
                    f" path={path}"
                )

                if response.status_code >= 400:
                    errors.append(f"{profile}: HTTP {response.status_code}")
                    continue

                if cf_mitigated == "challenge":
                    errors.append(
                        f"{profile}: Cloudflare Challenge Page "
                        "(cf-mitigated=challenge)"
                    )
                    continue

                if not body:
                    errors.append(f"{profile}: respuesta vacía")
                    continue

                if looks_like_expected_page(body):
                    print("[HTTP OK] HTML real de AniZone aceptado")
                    return body

                lowered = body.casefold()
                markers = [
                    marker
                    for marker in (
                        "just a moment",
                        "cf-chl-",
                        "challenge-platform",
                        "/cdn-cgi/challenge-platform/",
                        "need_captcha",
                    )
                    if marker in lowered
                ]
                errors.append(
                    f"{profile}: HTML 200 no coincide con la página esperada; "
                    f"markers={markers or 'none'}"
                )

            except Exception as exc:
                errors.append(
                    f"{profile}: {type(exc).__name__}: {exc}"
                )

        print("\\n[HTTP ERROR]")
        for error in errors:
            print("   ", error)
        return ""

    # ============================================================
    # 01
    # ============================================================

    def test_01_transporte_directo_serie(self):
        """
        Primero comprobamos solamente HTTP.

        Si esto falla:
            problema = acceso HTTP / Cloudflare

        Si esto pasa:
            podemos empezar a culpar al parser.
        """

        page = self._direct_get(
            SERIES_URL,
            referer=f"{BASE_URL}/anime",
        )

        self.assertTrue(
            page,
            f"No se pudo descargar directamente {SERIES_URL}",
        )

        self.assertGreater(
            len(page),
            500,
            "AniZone devolvió HTML sospechosamente pequeño.",
        )

        self.assertIn(
            SERIES_SLUG,
            page,
            "El HTML descargado no parece pertenecer a la serie.",
        )

        print("\n[OK] Transporte HTTP directo funciona")
        print("     URL:", SERIES_URL)
        print("     HTML bytes:", len(page))

    # ============================================================
    # 02
    # ============================================================

    def test_02_validez_url_episodio(self):
        """La regex debe aceptar el episodio real de AniZone."""

        patron = self.extractor._VALID_URL

        match = re.match(
            patron,
            EPISODE_1_URL,
        )

        self.assertIsNotNone(
            match,
            f"La regex no aceptó la URL: {EPISODE_1_URL}",
        )

        self.assertEqual(
            match.group("anime_id"),
            SERIES_SLUG,
        )

        self.assertEqual(
            match.group("ep_no"),
            "1",
        )

        print(
            "\n[OK] URL episodio reconocida:",
            EPISODE_1_URL,
        )

    # ============================================================
    # 03
    # ============================================================

    def test_03_rechaza_url_serie(self):
        """
        extract() debe aceptar episodios,
        no la ficha principal de la serie.
        """

        with self.assertRaises(ValueError):
            self.extractor.extract(SERIES_URL)

        with self.assertRaises(ValueError):
            self.extractor.extract(
                "https://youtube.com"
            )

        print(
            "\n[OK] Distingue serie vs episodio."
        )

    # ============================================================
    # 04
    # ============================================================

    def test_04_lista_links_reales_de_capitulos(self):
        """
        Descarga la ficha LIVE y pasa el HTML real
        a _episode_entries().
        """

        page = self._direct_get(
            SERIES_URL,
            referer=f"{BASE_URL}/anime",
        )

        self.assertTrue(
            page,
            f"No se pudo descargar {SERIES_URL}",
        )

        entries = self.extractor._episode_entries(
            page,
            SERIES_SLUG,
        )

        self.assertTrue(
            entries,
            "AniZoneExtractor._episode_entries() "
            "no encontró episodios.",
        )

        by_episode = {
            str(item["episode"]): item
            for item in entries
        }

        print("\n[INFO] Episodios encontrados por parser:")

        for episode, item in by_episode.items():
            print(
                f"     {episode:>4} -> "
                f"{item.get('url')}"
            )

        # Comprobamos puntos representativos.
        for episode in ("1", "2", "12"):

            self.assertIn(
                episode,
                by_episode,
                f"No se encontró Episode {episode}.",
            )

            expected = (
                f"{SERIES_URL}/{episode}"
            )

            self.assertEqual(
                by_episode[episode]["url"],
                expected,
                f"URL inesperada para episodio {episode}.",
            )

        regular = [
            episode
            for episode in by_episode
            if re.fullmatch(
                r"\d+(?:\.\d+)?",
                episode,
            )
        ]

        self.assertEqual(
            len(regular),
            12,
            (
                "Se esperaban 12 episodios regulares; "
                f"encontrados: {regular}"
            ),
        )

        print(
            "\n[OK] Parser de episodios funciona."
        )

        print(
            "[OK] Episodios regulares:",
            sorted(
                regular,
                key=float,
            ),
        )

        # s1 puede existir o no en la ficha actual.
        if "s1" in by_episode:
            print(
                "[INFO] Especial s1 encontrado:",
                by_episode["s1"]["url"],
            )
        else:
            print(
                "[INFO] AniZone no publicó s1 "
                "en la ficha descargada actualmente."
            )

    # ============================================================
    # 05
    # ============================================================

    def test_05_list_episodes_y_metadata(self):
        """
        Comprueba la API pública list_episodes()
        usando nuestro transporte LIVE.
        """

        episodes = self.extractor.list_episodes(
            SERIES_ID
        )

        print(
            "\n[INFO] list_episodes():",
            episodes,
        )

        self.assertTrue(
            episodes,
            "list_episodes() devolvió vacío.",
        )

        episodes_str = [
            str(value)
            for value in episodes
        ]

        self.assertIn(
            "1",
            episodes_str,
        )

        self.assertIn(
            "12",
            episodes_str,
        )

        regular = [
            value
            for value in episodes_str
            if re.fullmatch(
                r"\d+(?:\.\d+)?",
                value,
            )
        ]

        self.assertEqual(
            len(regular),
            12,
        )

        page = self._direct_get(
            SERIES_URL,
            referer=f"{BASE_URL}/anime",
        )

        metadata = self.extractor._series_metadata(
            SERIES_SLUG,
            page=page,
        )

        self.assertTrue(
            metadata,
            "No se pudo extraer metadata.",
        )

        self.assertEqual(
            metadata.get("total_episodes"),
            12,
        )

        print("\n[OK] list_episodes() funciona")
        print(
            "[OK] total_episodes:",
            metadata.get("total_episodes"),
        )
        print(
            "[OK] title:",
            metadata.get("title"),
        )

    # ============================================================
    # 06
    # ============================================================

    def test_06_extrae_episode_1_sub_english(self):
        """
        Prueba extracción REAL del episodio 1
        en modo EN SUB.
        """

        result = self.extractor.get_episode(
            SERIES_ID,
            "1",
            dub=False,
        )

        print(
            "\n[INFO] Resultado SUB:"
        )

        for key, value in result.items():
            # No imprimir URLs gigantes completas.
            if key == "url":
                parsed = urllib.parse.urlsplit(
                    str(value)
                )
                print(
                    f"     {key}: "
                    f"{parsed.scheme}://"
                    f"{parsed.netloc}"
                    f"{parsed.path}"
                )
            else:
                print(
                    f"     {key}: {value}"
                )

        self.assertIsInstance(
            result,
            dict,
        )

        self.assertEqual(
            result.get("extractor"),
            "anizone",
        )

        self.assertEqual(
            result.get("episode_url"),
            EPISODE_1_URL,
        )

        stream_url = str(
            result.get("url") or ""
        )

        self.assertTrue(
            stream_url.startswith(
                ("http://", "https://")
            ),
            f"Stream inválido: {stream_url!r}",
        )

        protocol = str(
            result.get("protocol") or ""
        ).casefold()

        is_hls = (
            ".m3u8" in stream_url.casefold()
            or "m3u8" in protocol
            or "hls" in protocol
        )

        self.assertTrue(
            is_hls,
            (
                "El stream no parece HLS.\n"
                f"URL: {stream_url}\n"
                f"Protocol: {protocol}"
            ),
        )

        subtitle_url = str(
            result.get("subtitle_url") or ""
        )

        self.assertTrue(
            subtitle_url.startswith(
                ("http://", "https://")
            ),
            (
                "No se detectó subtítulo "
                "externo en inglés."
            ),
        )

        subtitle_lang = str(
            result.get("subtitle_lang") or ""
        ).casefold()

        self.assertIn(
            subtitle_lang,
            ("en", "eng", "english"),
        )

        audio_lang = str(
            result.get("audio_lang") or ""
        )

        self.assertTrue(
            audio_lang,
            "No se detectó audio_lang.",
        )

        print(
            "\n[OK] EN SUB extraído"
        )

        print(
            "     Episode:",
            result.get("episode_url"),
        )

        print(
            "     Stream host:",
            urllib.parse.urlsplit(
                stream_url
            ).netloc,
        )

        print(
            "     Format:",
            result.get("format_id"),
        )

        print(
            "     Protocol:",
            result.get("protocol"),
        )

        print(
            "     Audio:",
            audio_lang,
        )

        print(
            "     Subtitle:",
            subtitle_url,
        )

    # ============================================================
    # 07
    # ============================================================

    def test_07_extrae_episode_1_dub_english(self):
        """
        Mismo episodio, pero seleccionando audio inglés.
        """

        result = self.extractor.get_episode(
            SERIES_ID,
            "1",
            dub=True,
        )

        self.assertIsInstance(
            result,
            dict,
        )

        self.assertEqual(
            result.get("extractor"),
            "anizone",
        )

        self.assertEqual(
            result.get("episode_url"),
            EPISODE_1_URL,
        )

        stream_url = str(
            result.get("url") or ""
        )

        self.assertTrue(
            stream_url.startswith(
                ("http://", "https://")
            )
        )

        protocol = str(
            result.get("protocol") or ""
        ).casefold()

        self.assertTrue(
            ".m3u8" in stream_url.casefold()
            or "m3u8" in protocol
            or "hls" in protocol,
            (
                "El stream DUB no parece HLS.\n"
                f"{stream_url}"
            ),
        )

        audio_lang = str(
            result.get("audio_lang") or ""
        ).casefold()

        self.assertTrue(
            any(
                value in audio_lang
                for value in (
                    "en",
                    "eng",
                    "english",
                )
            ),
            (
                "No se seleccionó audio inglés: "
                f"{audio_lang!r}"
            ),
        )

        # En DUB no queremos cargar subtítulo
        # externo automáticamente.
        self.assertFalse(
            result.get("subtitle_url")
        )

        print(
            "\n[OK] EN DUB extraído"
        )

        print(
            "     Episode:",
            result.get("episode_url"),
        )

        print(
            "     Stream host:",
            urllib.parse.urlsplit(
                stream_url
            ).netloc,
        )

        print(
            "     Format:",
            result.get("format_id"),
        )

        print(
            "     Protocol:",
            result.get("protocol"),
        )

        print(
            "     Audio:",
            result.get("audio_lang"),
        )

    # ============================================================
    # 08
    # ============================================================

    def test_08_extract_directo_de_url(self):
        """
        Prueba final.

        Llama extract() directamente con:

            https://anizone.to/anime/eu8bdgty/1
        """

        result = self.extractor.extract(
            EPISODE_1_URL
        )

        self.assertIsInstance(
            result,
            dict,
        )

        self.assertEqual(
            result.get("extractor"),
            "anizone",
        )

        self.assertEqual(
            result.get("episode_url"),
            EPISODE_1_URL,
        )

        stream_url = str(
            result.get("url") or ""
        )

        self.assertTrue(
            stream_url.startswith(
                ("http://", "https://")
            ),
            f"Stream inválido: {stream_url!r}",
        )

        print(
            "\n[OK] extract(URL) directo funciona"
        )

        print(
            "     Episode:",
            result.get("episode_url"),
        )

        print(
            "     Media host:",
            urllib.parse.urlsplit(
                stream_url
            ).netloc,
        )


if __name__ == "__main__":
    unittest.main(
        verbosity=2
    )