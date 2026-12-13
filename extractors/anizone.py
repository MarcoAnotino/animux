import codecs
import concurrent.futures
import html
import json
import os
import re
import shutil
import subprocess
import urllib.parse
from html.parser import HTMLParser

from .base import (
    BaseAnimeExtractor,
    ServerCandidate,
    _clean_text,
    _source_id,
    _split_source_id,
    infer_stream_metadata,
)

class _AniDBVisibleTextParser(HTMLParser):
    """Collect visible text and the main H1 from an AniDB detail page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_h1 = False
        self.h1_parts = []
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "h1":
            self.in_h1 = True

    def handle_endtag(self, tag):
        tag = tag.casefold()
        if tag in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag == "h1":
            self.in_h1 = False

    def handle_data(self, data):
        if self.skip_depth:
            return
        value = _clean_text(str(data or ""))
        if not value:
            return
        self.chunks.append(value)
        if self.in_h1:
            self.h1_parts.append(value)

    @property
    def h1(self):
        return _clean_text(" ".join(self.h1_parts))


class AniZoneExtractor(BaseAnimeExtractor):
    """Extractor for AniZone's server-rendered anime and episode pages.

    AniZone exposes its default Vidstack player configuration directly in the
    episode HTML.  The configuration contains the HLS master URL and external
    subtitle tracks, while the surrounding page advertises available audio
    languages.  No Livewire mutation is required for the default VARYG source.
    """

    site_name = "anizone"
    supports_dub = True
    base_url = "https://anizone.to"
    _VALID_URL = (
        r"https?://(?:www\.)?anizone\.to/anime/"
        r"(?P<anime_id>[A-Za-z0-9_-]+)/(?P<ep_no>[A-Za-z0-9._-]+)/?$"
    )

    _AUDIO_ALIASES = {
        "english": "en,eng,english",
        "japanese": "ja,jpn,japanese",
        "korean": "ko,kor,korean",
        "chinese": "zh,zho,chi,chinese",
    }

    def __init__(self):
        super().__init__()
        self.request_timeout = float(os.getenv("ANIMUX_ANIZONE_TIMEOUT", "12"))
        self._series_cache = {}
        self._episode_page_cache = {}
        # Canonical episode URLs discovered from the series page. AniZone
        # publishes the final href for every episode (including specials such
        # as s1), so playback should reuse those links instead of reconstructing
        # a path from the episode number.
        self._episode_url_cache = {}
        # Browser-impersonated sessions used by AniZone HTTP transport.
        # Keeping them alive preserves cookies between series -> episode requests.
        self._cffi_sessions = {}

    def _debug(self, message):
        if os.getenv("ANIMUX_ANIZONE_DEBUG", "0") == "1":
            self._log(f"[anizone][debug] {message}")

    @staticmethod
    def _cloudflare_blocked(body):
        """Fallback detector for an actual Cloudflare interstitial page.

        Do NOT treat `/cdn-cgi/challenge-platform/` or `cf-chl-*` as proof of
        blocking. Cloudflare JavaScript Detections can inject those references
        into otherwise valid HTML pages.

        When curl_cffi's Python API is used, `_download_webpage()` relies on the
        official `cf-mitigated: challenge` response header instead.
        """
        value = str(body or "").casefold()
        if not value:
            return False

        strong_markers = (
            "<title>just a moment",
            "<title>attention required",
            "enable javascript and cookies to continue",
            "verify you are human",
            "performing security verification",
        )
        return any(marker in value for marker in strong_markers)

    @staticmethod
    def _curl_cffi_cli():
        for candidate in (
            "/opt/homebrew/bin/curl-cffi",
            "/usr/local/bin/curl-cffi",
            shutil.which("curl-cffi") or "",
        ):
            if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return ""

    def _download_webpage(self, url, referer=None):
        """Download AniZone HTML without false-positive Cloudflare blocking.

        Preferred transport is curl_cffi's Python API because it:
        - impersonates a real browser TLS fingerprint;
        - exposes response headers, including `cf-mitigated`;
        - keeps cookies in a persistent Session.

        CLI curl-cffi and the base urllib transport remain fallbacks.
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

        # 1) Preferred path: curl_cffi Python API.
        try:
            from curl_cffi import requests as cffi_requests
        except Exception as exc:
            cffi_requests = None
            self._debug(f"curl_cffi python unavailable: {exc}")

        if cffi_requests is not None:
            for profile in ("chrome", "safari"):
                try:
                    session = self._cffi_sessions.get(profile)
                    if session is None:
                        session = cffi_requests.Session(impersonate=profile)
                        self._cffi_sessions[profile] = session

                    response = session.get(
                        url,
                        headers=headers,
                        timeout=self.request_timeout,
                        allow_redirects=True,
                    )
                    body = response.text or ""
                    cf_mitigated = str(
                        response.headers.get("cf-mitigated") or ""
                    ).casefold()

                    self._debug(
                        f"HTTP python/{profile} "
                        f"status={response.status_code} "
                        f"bytes={len(body)} "
                        f"cf-mitigated={cf_mitigated or '-'} "
                        f"path={urllib.parse.urlsplit(url).path}"
                    )

                    if cf_mitigated == "challenge":
                        self._debug(
                            f"HTTP python/{profile} Cloudflare challenge"
                        )
                        continue

                    if response.ok and body:
                        return body

                except Exception as exc:
                    self._debug(
                        f"HTTP python/{profile} failed: "
                        f"{type(exc).__name__}: {exc}"
                    )

        # 2) CLI fallback for environments with curl-cffi executable only.
        curl_cffi = self._curl_cffi_cli()
        if curl_cffi:
            for profile in ("chrome", "safari"):
                command = [
                    curl_cffi,
                    "get",
                    "--body",
                    "--timeout",
                    str(int(self.request_timeout)),
                    "--impersonate",
                    profile,
                    "--",
                    url,
                ]
                if referer:
                    command.append(f"Referer:{referer}")

                try:
                    result = subprocess.run(
                        command,
                        capture_output=True,
                        text=True,
                        timeout=self.request_timeout + 3,
                        check=False,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    self._debug(
                        f"HTTP cli/{profile} failed: {type(exc).__name__}"
                    )
                    continue

                body = result.stdout or ""
                self._debug(
                    f"HTTP cli/{profile} "
                    f"rc={result.returncode} "
                    f"bytes={len(body)} "
                    f"path={urllib.parse.urlsplit(url).path}"
                )

                if (
                    result.returncode == 0
                    and body
                    and not self._cloudflare_blocked(body)
                ):
                    return body

        # 3) Last resort: existing base transport.
        page = super()._download_webpage(url, referer=referer)
        if page and not self._cloudflare_blocked(page):
            self._debug(
                f"HTTP urllib bytes={len(page)} "
                f"path={urllib.parse.urlsplit(url).path}"
            )
            return page

        return ""

    @staticmethod
    def _slug_from_value(value):
        source, identifier = _split_source_id(value)
        if source and source != "anizone":
            raise ValueError(f"El identificador pertenece a {source}.")
        value = str(identifier or "").strip()
        if value.startswith("http"):
            path = urllib.parse.urlsplit(value).path.rstrip("/")
            match = re.search(r"/anime/([A-Za-z0-9_-]+)$", path)
            if not match:
                raise ValueError("URL de AniZone no válida.")
            return match.group(1)
        if re.fullmatch(r"[A-Za-z0-9_-]+", value):
            return value
        return ""

    def _series_url(self, value):
        slug = self._slug_from_value(value)
        if slug:
            return f"{self.base_url}/anime/{slug}"
        matches = self.search(str(value or ""))
        if not matches:
            raise RuntimeError(f"AniZone no encontró {value!r}.")
        return str(matches[0].get("url") or "")

    @staticmethod
    def _decode_js_payload(value):
        value = html.unescape(str(value or ""))
        # AniZone serializes JSON inside a quoted Alpine attribute using
        # \u0022 and escaped slashes.  unicode_escape decodes those JS-style
        # sequences; the extra replacements also tolerate markdown-captured
        # fixtures where punctuation was escaped one additional time.
        try:
            value = codecs.decode(value, "unicode_escape")
        except Exception:
            pass
        value = (
            value.replace(r"\/", "/")
            .replace(r"\_", "_")
            .replace(r"\:", ":")
            .replace(r"\`", "`")
        )
        # Markdown captures may add a backslash before decoded Unicode glyphs
        # (for example \\u4ffa -> \俺). Such a slash is not valid JSON.
        value = re.sub(r'\\(?=[^\\\"/bfnrtu])', '', value)
        return value

    @classmethod
    def _json_parse_attribute(cls, page, variable):
        page = page or ""
        markers = (
            f"{variable}: JSON.parse('",
            f"{variable}: JSON\\.parse\\('",
        )
        start = -1
        marker = ""
        for candidate in markers:
            start = page.find(candidate)
            if start >= 0:
                marker = candidate
                break
        if start < 0:
            return None
        start += len(marker)
        end = page.find("')", start)
        if end < 0:
            return None
        decoded = cls._decode_js_payload(page[start:end])
        try:
            return json.loads(decoded)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None

    @classmethod
    def _english_title(cls, page):
        titles = cls._json_parse_attribute(page, "anmTitles")
        if isinstance(titles, dict):
            for key in ("1", "10", "40"):
                value = _clean_text(str(titles.get(key) or ""))
                if value:
                    return value
            # Fallback to the first mostly-ASCII localized title.
            for value in titles.values():
                value = _clean_text(str(value or ""))
                if value and sum(ord(ch) < 128 for ch in value) / max(1, len(value)) > 0.8:
                    return value
        page = page or ""
        start = page.find("<title>")
        if start >= 0:
            end = page.find("</title>", start + 7)
            if end >= 0:
                title = _clean_text(page[start + 7:end])
                title = re.sub(r"\s+[—-]\s+AniZone\s*$", "", title, flags=re.I)
                title = re.sub(r"^Episode\s+[^-]+\s*-\s*", "", title, flags=re.I)
                if title:
                    return title
        return ""

    @staticmethod
    def _cover_url(page):
        candidates = re.findall(
            r"https?://(?:www\.)?anizone\.to/images/anime/[^\"'<>\s)]+",
            html.unescape(page or ""),
            re.I,
        )
        for value in candidates:
            if value.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                return value.split("](", 1)[0]
        return ""

    @staticmethod
    def _episode_entries(page, slug):
        """Parse the canonical episode links published on an AniZone series page.

        AniZone renders each entry as an anchor such as
        ``/anime/<slug>/1`` (or ``/anime/<slug>/s1`` for specials). Keep the
        exact href so later playback follows the site-provided route rather
        than inventing one.
        """
        decoded = html.unescape(page or "")
        pattern = re.compile(
            rf"<a\b(?P<attrs>[^>]*?)href=[\"'](?P<href>(?:https?://(?:www\.)?anizone\.to)?/anime/{re.escape(slug)}/(?P<episode>[A-Za-z0-9._-]+)(?:[?#][^\"']*)?)[\"'](?P<tail>[^>]*)>(?P<body>.*?)</a>",
            re.I | re.S,
        )
        entries = []
        seen = set()
        for match in pattern.finditer(decoded):
            episode = _clean_text(match.group("episode"))
            if not episode or episode in seen:
                continue
            seen.add(episode)
            href = urllib.parse.urljoin(
                "https://anizone.to", match.group("href").replace("\\/", "/")
            )
            body = match.group("body")
            title_match = re.search(
                r"<h3[^>]*>\s*Episode\s+[^<]+(?:<span[^>]*>\s*:?\s*(.*?)</span>)?",
                body,
                re.I | re.S,
            )
            episode_title = ""
            if title_match and title_match.group(1):
                episode_title = _clean_text(re.sub(r"<[^>]+>", " " , title_match.group(1)))
            entries.append({
                "episode": episode,
                "url": href,
                "title": episode_title,
            })

        def key(item):
            value = item["episode"]
            try:
                return (0, float(value))
            except ValueError:
                special = re.match(r"([A-Za-z]+)([0-9.]+)$", value)
                if special:
                    try:
                        return (1, special.group(1).casefold(), float(special.group(2)))
                    except ValueError:
                        pass
                return (2, value.casefold())

        return sorted(entries, key=key)

    @classmethod
    def _episode_numbers(cls, page, slug):
        return [item["episode"] for item in cls._episode_entries(page, slug)]

    def _series_metadata(self, slug, page=None):
        if slug in self._series_cache and page is None:
            return dict(self._series_cache[slug])
        url = f"{self.base_url}/anime/{slug}"
        page = page if page is not None else self._download_webpage(url, referer=f"{self.base_url}/anime")
        if not page:
            return {}
        entries = self._episode_entries(page, slug)
        for item in entries:
            self._episode_url_cache[(slug, item["episode"])] = item["url"]
        episodes = [item["episode"] for item in entries]
        result = {
            "id": _source_id(self.site_name, slug),
            "title": self._english_title(page) or slug.replace("-", " "),
            # Count regular numeric episodes. Specials such as s1 remain in
            # list_episodes(), but should not turn a 12-episode season into 13.
            "total_episodes": len([ep for ep in episodes if re.fullmatch(r"\d+(?:\.\d+)?", ep)]),
            "extractor": self.site_name,
            "url": url,
            "cover_url": self._cover_url(page),
        }
        self._series_cache[slug] = dict(result)
        return result

    @classmethod
    def _index_items(cls, page, query=""):
        """Parse AniZone's structured search results from Alpine `items`.

        `/anime?search=...` currently embeds the filtered results directly in:

            x-data="{ items: JSON.parse('[...]'), ... }"

        The cards are rendered client-side from that array, so the server HTML
        may contain no literal `<a href="/anime/...">` anchors even though the
        search result is already present.
        """
        payload = cls._json_parse_attribute(page, "items")
        if not isinstance(payload, list):
            return []

        results = []
        seen = set()

        for raw in payload:
            if not isinstance(raw, dict):
                continue

            slug = _clean_text(str(raw.get("slug") or ""))
            if not re.fullmatch(r"[A-Za-z0-9_-]+", slug) or slug in seen:
                continue
            seen.add(slug)

            titles = []

            main_title = _clean_text(str(raw.get("main_title") or ""))
            if main_title:
                titles.append(main_title)

            title_list = raw.get("title_list") or {}
            if isinstance(title_list, dict):
                for value in title_list.values():
                    value = _clean_text(str(value or ""))
                    if value and value not in titles:
                        titles.append(value)

            # Use the title that best matches the user's query. This is
            # important because AniZone's canonical/main title can be Japanese
            # romaji while `title_list` contains the English alias.
            title = main_title or slug.replace("-", " ")
            if titles and query:
                title = max(
                    titles,
                    key=lambda value: cls._quick_title_score(query, value),
                )
            elif titles:
                # Prefer common English/localized title slots when present.
                preferred = ""
                if isinstance(title_list, dict):
                    for key in ("1", "10", "40"):
                        preferred = _clean_text(str(title_list.get(key) or ""))
                        if preferred:
                            break
                title = preferred or titles[0]

            try:
                total_episodes = int(raw.get("episode_count") or 0)
            except (TypeError, ValueError):
                total_episodes = 0

            cover = html.unescape(str(raw.get("cover") or "")).replace("\\/", "/")
            if cover.startswith("http://"):
                cover = "https://" + cover[len("http://"):]

            results.append({
                "id": _source_id(cls.site_name, slug),
                "title": title,
                "total_episodes": total_episodes,
                "extractor": cls.site_name,
                "url": f"{cls.base_url}/anime/{slug}",
                "cover_url": cover,
                "main_title": main_title,
                "aliases": titles,
            })

        return results

    @staticmethod
    def _index_slugs(page):
        """Return unique anime slugs from an AniZone index/search fragment."""
        slugs = []
        seen = set()
        for match in re.finditer(
            r'href=["\'](?:https?://(?:www\.)?anizone\.to)?/anime/([A-Za-z0-9_-]+)(?:/)?["\']',
            html.unescape(page or ""),
            re.I,
        ):
            slug = match.group(1)
            if slug not in seen:
                seen.add(slug)
                slugs.append(slug)
        return slugs

    @staticmethod
    def _livewire_component(page):
        """Extract the AniZone anime-index Livewire snapshot and CSRF token."""
        page = str(page or "")
        csrf = ""
        match = re.search(
            r'''<meta[^>]+name=["']csrf-token["'][^>]+content=["']([^"']+)''',
            page,
            re.I,
        )
        if match:
            csrf = html.unescape(match.group(1))
        if not csrf:
            match = re.search(r'''data-csrf=["']([^"']+)''', page, re.I)
            if match:
                csrf = html.unescape(match.group(1))

        for match in re.finditer(r'''wire:snapshot=["']([^"']+)["']''', page, re.I):
            raw = html.unescape(match.group(1))
            try:
                snapshot = json.loads(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            memo = snapshot.get("memo") if isinstance(snapshot, dict) else None
            data = snapshot.get("data") if isinstance(snapshot, dict) else None
            name = str((memo or {}).get("name") or "")
            path = str((memo or {}).get("path") or "")
            if isinstance(data, dict) and "search" in data and (
                "anime" in name.casefold() or path.strip("/") == "anime"
            ):
                return raw, csrf
        return "", csrf

    def _livewire_search(self, query):
        """Ask AniZone's Livewire component to apply the search property.

        The initial GET and the subsequent POST must share the same browser
        session. Laravel/Livewire ties the CSRF token to the session cookie;
        sending the POST through the old urllib `_request_text()` loses that
        cookie and AniZone answers HTTP 419.

        In normal live operation `_download_webpage()` creates a persistent
        curl_cffi Session, so reuse that exact session for /livewire/update.
        `_request_text()` remains as a compatibility fallback for tests and
        installations without curl_cffi.
        """
        initial = self._download_webpage(
            f"{self.base_url}/anime", referer=self.base_url
        )
        if not initial:
            return ""

        snapshot, csrf = self._livewire_component(initial)
        if not snapshot:
            self._debug("Livewire anime-index snapshot not found")
            return ""

        payload_obj = {
            "components": [{
                "snapshot": snapshot,
                "updates": {"search": query},
                "calls": [],
            }]
        }
        payload = json.dumps(payload_obj).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Livewire": "true",
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/anime",
        }
        if csrf:
            headers["X-CSRF-TOKEN"] = csrf

        response_text = ""

        # Preferred path: reuse the exact curl_cffi session that fetched the
        # Livewire snapshot. This preserves laravel_session / XSRF cookies.
        sessions = []
        for profile in ("chrome", "safari"):
            session = self._cffi_sessions.get(profile)
            if session is not None:
                sessions.append((profile, session))

        for profile, session in sessions:
            try:
                response = session.post(
                    f"{self.base_url}/livewire/update",
                    data=payload,
                    headers=headers,
                    timeout=self.request_timeout,
                    allow_redirects=True,
                )
                body = response.text or ""
                cf_mitigated = str(
                    response.headers.get("cf-mitigated") or ""
                ).casefold()

                self._debug(
                    f"Livewire python/{profile} "
                    f"status={response.status_code} "
                    f"bytes={len(body)} "
                    f"cf-mitigated={cf_mitigated or '-'}"
                )

                if cf_mitigated == "challenge":
                    continue

                if response.ok and body:
                    response_text = body
                    break

                # 419 is the important diagnostic here: it means the server
                # rejected the CSRF/session pair, so try another retained
                # browser session before falling back.
                if response.status_code == 419:
                    self._debug(
                        f"Livewire python/{profile} CSRF/session rejected (419)"
                    )

            except Exception as exc:
                self._debug(
                    f"Livewire python/{profile} failed: "
                    f"{type(exc).__name__}: {exc}"
                )

        # Compatibility fallback. Existing unit tests mock `_request_text()`,
        # and environments without curl_cffi can still try the old transport.
        if not response_text:
            response_text = self._request_text(
                f"{self.base_url}/livewire/update",
                data=payload,
                headers={
                    key: value
                    for key, value in headers.items()
                    if key != "Referer"
                },
                referer=f"{self.base_url}/anime",
            )

        if not response_text:
            self._debug("Livewire update returned no response")
            return ""

        try:
            data = json.loads(response_text)
        except (TypeError, ValueError, json.JSONDecodeError):
            self._debug("Livewire update did not return JSON")
            return ""

        components = data.get("components") if isinstance(data, dict) else None
        if not isinstance(components, list):
            return ""

        for component in components:
            if not isinstance(component, dict):
                continue
            effects = component.get("effects") or {}
            rendered = effects.get("html") if isinstance(effects, dict) else ""
            if rendered:
                self._debug("Livewire search fragment received")
                return str(rendered)

        return ""

    @staticmethod
    def _quick_title_score(query, title):
        def norm(value):
            value = _clean_text(str(value or "")).casefold()
            value = re.sub(r"[^a-z0-9]+", " ", value)
            return " ".join(value.split())
        left = norm(query)
        right = norm(title)
        if not left or not right:
            return 0.0
        if left == right:
            return 1.0
        lt = set(left.split())
        rt = set(right.split())
        token = len(lt & rt) / max(1, len(lt | rt))
        import difflib
        return (difflib.SequenceMatcher(None, left, right).ratio() * 0.65) + (token * 0.35)

    def _search_site_candidates(self, query):
        """Fetch AniZone candidates for one concrete title spelling.

        Prefer the structured `items: JSON.parse(...)` payload already embedded
        by `/anime?search=...`. Literal anchors are only a compatibility
        fallback because AniZone currently renders the result cards client-side.
        """
        page = self._download_webpage(
            f"{self.base_url}/anime?search={urllib.parse.quote_plus(query)}",
            referer=f"{self.base_url}/anime",
        )

        direct_items = self._index_items(page, query=query)
        direct_slugs = self._index_slugs(page)

        self._debug(
            f"GET search items={len(direct_items)} "
            f"slugs={len(direct_slugs)} query={query!r}"
        )

        max_probe = max(
            8,
            int(os.getenv("ANIMUX_ANIZONE_SEARCH_PROBE", "16")),
        )

        # Current AniZone path: the GET already contains the filtered cards in
        # Alpine's structured `items` array. No Livewire POST is necessary.
        if direct_items:
            return direct_items[:max_probe]

        slugs = list(direct_slugs)

        # Compatibility fallback for deployments that don't serialize `items`
        # into the GET response.
        if not slugs or len(slugs) > 12:
            live_page = self._livewire_search(query)

            live_items = self._index_items(live_page, query=query)
            live_slugs = self._index_slugs(live_page)

            self._debug(
                f"Livewire search items={len(live_items)} "
                f"slugs={len(live_slugs)} query={query!r}"
            )

            if live_items:
                return live_items[:max_probe]

            if live_slugs:
                slugs = live_slugs

        slugs = slugs[:max_probe]
        if not slugs:
            return []

        # Legacy/fallback path when only literal hrefs are available.
        results = []
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(4, len(slugs))
        ) as executor:
            futures = [
                executor.submit(self._series_metadata, slug)
                for slug in slugs
            ]
            for future in futures:
                try:
                    item = future.result()
                except Exception:
                    item = {}
                if item:
                    results.append(item)

        return results

    @classmethod
    def _aliases_from_anidb_detail(cls, page, expected_title=""):
        """Extract original/romaji and synonym titles from an AniDB detail page."""
        parser = _AniDBVisibleTextParser()
        try:
            parser.feed(page or "")
        except Exception:
            return []
        chunks = parser.chunks
        main = parser.h1 or _clean_text(expected_title)
        aliases = []
        seen = set()

        def norm(value):
            value = _clean_text(str(value or "")).casefold()
            value = re.sub(r"[^a-z0-9]+", " ", value)
            return " ".join(value.split())

        def add(value):
            value = _clean_text(str(value or ""))
            if not value or len(value) > 140:
                return
            key = norm(value)
            if not key or key == norm(main) or key in seen:
                return
            if re.fullmatch(r"(?:19|20)\d{2}", value):
                return
            if re.fullmatch(r"\d+(?:\.\d+)?(?:m|min|h)?", value, re.I):
                return
            seen.add(key)
            aliases.append(value)

        # Structured data, when present, is the safest source of alternates.
        pattern = re.compile(
            r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            re.I | re.S,
        )
        for match in pattern.finditer(page or ""):
            try:
                payload = json.loads(html.unescape(match.group(1)))
            except Exception:
                continue
            values = payload if isinstance(payload, list) else [payload]
            for item in values:
                if not isinstance(item, dict):
                    continue
                for key in ("alternateName", "alternativeHeadline"):
                    value = item.get(key)
                    if isinstance(value, list):
                        for child in value:
                            add(child)
                    else:
                        add(value)

        main_norm = norm(main)
        main_index = next(
            (i for i, value in enumerate(chunks) if norm(value) == main_norm),
            -1,
        )
        blocked = {
            "trailer", "share", "log in to add to list", "mal", "anilist",
            "anidb", "kitsu", "finished airing", "currently airing",
            "official site", "watch now", "studio", "episodes", "synopsis",
            "details", "seasons", "relations",
        }
        if main_index >= 0:
            for value in chunks[main_index + 1:main_index + 24]:
                low = value.casefold().strip()
                if low in {"synopsis", "details", "episodes", "seasons"}:
                    break
                if low in blocked:
                    continue
                if re.match(r"^(winter|spring|summer|fall)\s+\d{4}$", low):
                    continue
                if re.match(r"^(tv|movie|ona|ova|special)\b", low):
                    continue
                word_count = len(re.findall(r"[A-Za-z0-9]+", value))
                if word_count >= 3 or any(ord(ch) > 127 for ch in value):
                    add(value)

        for index, value in enumerate(chunks):
            if value.casefold().strip() != "synonyms":
                continue
            for candidate in chunks[index + 1:index + 4]:
                if candidate.casefold().strip() in {"relations", "synopsis", "details"}:
                    break
                for alias in candidate.split(","):
                    add(alias)
                if aliases:
                    break
            break
        return aliases

    def _anidb_alias_queries(self, query):
        """Resolve alternate spellings through the already-supported AniDB."""
        try:
            from .anidb import AniDBExtractor
            extractor = AniDBExtractor()
            rows = extractor.search(query)
        except Exception as exc:
            self._debug(f"AniDB alias lookup failed: {exc}")
            return []
        ranked = sorted(
            ((self._quick_title_score(query, row.get("title", "")), row) for row in rows),
            key=lambda pair: pair[0],
            reverse=True,
        )
        aliases = []
        seen = set()
        for score, row in ranked[:3]:
            if score < 0.48:
                continue
            try:
                page = extractor._http_get(
                    row.get("url") or "",
                    referer=f"{extractor.base_url}/browse",
                )
            except Exception:
                page = ""
            values = self._aliases_from_anidb_detail(page, row.get("title", ""))
            for value in values:
                key = _clean_text(value).casefold()
                if key and key not in seen and key != query.casefold():
                    seen.add(key)
                    aliases.append(value)
        self._debug(f"AniDB aliases={aliases[:6] if aliases else 'none'}")
        return aliases[:6]

    def search(self, title, dub=False):
        query = _clean_text(str(title or ""))
        if not query:
            return []

        results = self._search_site_candidates(query)

        def rank(values):
            ranked = sorted(
                ((self._quick_title_score(query, item.get("title", "")), item) for item in values),
                key=lambda pair: pair[0],
                reverse=True,
            )
            if os.getenv("ANIMUX_ANIZONE_DEBUG", "0") == "1":
                summary = ", ".join(
                    f"{score:.2f}:{item.get('title','')}" for score, item in ranked[:5]
                )
                self._debug(f"ranked={summary or 'none'}")
            return [item for score, item in ranked if score >= 0.58]

        good = rank(results)
        if not good:
            known_ids = {str(item.get("id") or "") for item in results}
            for alias in self._anidb_alias_queries(query):
                self._debug(f"retrying AniZone with alias={alias!r}")
                for item in self._search_site_candidates(alias):
                    item_id = str(item.get("id") or "")
                    if item_id and item_id not in known_ids:
                        known_ids.add(item_id)
                        results.append(item)
                good = rank(results)
                if good:
                    break

        limit = max(1, int(os.getenv("ANIMUX_ANIZONE_SEARCH_LIMIT", "12")))
        return good[:limit]

    def list_episodes(self, title_or_id, dub=False):
        slug = self._slug_from_value(title_or_id)
        if not slug:
            matches = self.search(str(title_or_id), dub=dub)
            if not matches:
                return []
            slug = self._slug_from_value(matches[0]["id"])
        url = f"{self.base_url}/anime/{slug}"
        page = self._download_webpage(url, referer=f"{self.base_url}/anime")
        if not page:
            return []
        entries = self._episode_entries(page, slug)
        for item in entries:
            self._episode_url_cache[(slug, item["episode"])] = item["url"]
        regular_count = sum(
            1 for item in entries
            if re.fullmatch(r"\d+(?:\.\d+)?", item["episode"])
        )
        self._debug(
            f"series slug={slug} episode_links={len(entries)} regular={regular_count}"
        )
        return [item["episode"] for item in entries]

    @classmethod
    def _player_config(cls, page):
        page = page or ""
        markers = (
            "vidstackPlayer(JSON.parse('",
            "vidstackPlayer(JSON\\.parse\\('",
        )
        start = -1
        marker = ""
        for candidate in markers:
            start = page.find(candidate)
            if start >= 0:
                marker = candidate
                break
        if start < 0:
            return {}
        start += len(marker)
        end = page.find("'))", start)
        if end < 0:
            end = page.find("')", start)
        if end < 0:
            return {}
        decoded = cls._decode_js_payload(page[start:end])
        try:
            data = json.loads(decoded)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _audio_languages(page):
        page = html.unescape(page or "")
        pos = page.find("Audio:")
        if pos < 0:
            return []
        # The language badges immediately follow the Audio label. Limit the
        # scan so a later metadata section cannot contaminate this video.
        segment = page[pos:pos + 120000]
        for boundary in ("Softsub:", "Hardsub:", "Subtitles:"):
            boundary_pos = segment.find(boundary)
            if boundary_pos > 0:
                segment = segment[:boundary_pos]
                break
        text = _clean_text(segment)
        languages = []
        for name in ("English", "Japanese", "Korean", "Chinese", "French", "Spanish", "German", "Italian"):
            if re.search(rf"\b{re.escape(name)}\b", text, re.I):
                languages.append(name.casefold())
        return languages

    @staticmethod
    def _english_subtitle(config):
        subtitles = config.get("subtitles") or []
        if not isinstance(subtitles, list):
            return ""
        candidates = []
        for item in subtitles:
            if not isinstance(item, dict):
                continue
            language = str(item.get("language") or "").casefold()
            title = str(item.get("title") or "").casefold()
            file_url = html.unescape(str(item.get("file") or "")).replace("\\/", "/")
            if not file_url or not (language.startswith("en") or "english" in title):
                continue
            forced = str(item.get("forced") or "").casefold() in {"yes", "true", "1"} or "forced" in title
            sdh = "sdh" in title
            default = bool(item.get("default"))
            score = (100 if default else 0) - (60 if forced else 0) - (10 if sdh else 0)
            candidates.append((score, file_url))
        return max(candidates, default=(0, ""))[1]

    def _episode_data(self, title_or_id, episode):
        slug = self._slug_from_value(title_or_id)
        if not slug:
            matches = self.search(str(title_or_id))
            if not matches:
                raise RuntimeError(f"AniZone no encontró {title_or_id!r}.")
            slug = self._slug_from_value(matches[0]["id"])
        episode = str(episode).strip()
        key = (slug, episode)
        # Discover canonical episode hrefs from the series page before playback.
        # This is deliberately done even though most routes look predictable:
        # AniZone also publishes special IDs (s1, etc.) and those links are the
        # source of truth.
        episode_url = self._episode_url_cache.get(key, "")
        if not episode_url:
            series_url = f"{self.base_url}/anime/{slug}"
            series_page = self._download_webpage(
                series_url, referer=f"{self.base_url}/anime"
            )
            if series_page:
                entries = self._episode_entries(series_page, slug)
                for item in entries:
                    self._episode_url_cache[(slug, item["episode"])] = item["url"]
                episode_url = self._episode_url_cache.get(key, "")
        if not episode_url:
            raise RuntimeError(
                f"AniZone no publicó un enlace para el episodio {episode}."
            )

        if key in self._episode_page_cache:
            page = self._episode_page_cache[key]
        else:
            page = self._download_webpage(
                episode_url, referer=f"{self.base_url}/anime/{slug}"
            )
            if not page:
                raise RuntimeError(f"AniZone no pudo cargar el episodio {episode}.")
            self._episode_page_cache[key] = page
        config = self._player_config(page)
        src = html.unescape(str(config.get("src") or "")).replace("\\/", "/")
        if not src:
            match = re.search(r"https?:\\?/\\?/[^\"'<>\s]+/master\.m3u8", page, re.I)
            if match:
                src = self._decode_js_payload(match.group(0)).replace("\\/", "/")
        if not src:
            raise RuntimeError("AniZone no expuso un stream HLS reproducible.")
        self._debug(
            f"episode slug={slug} ep={episode} audio={','.join(self._audio_languages(page)) or 'unknown'} "
            f"english_sub={'yes' if self._english_subtitle(config) else 'no'}"
        )
        return {
            "slug": slug,
            "episode_url": episode_url,
            "src": src,
            "config": config,
            "audio_languages": self._audio_languages(page),
        }

    def _result_for_mode(self, title_or_id, episode, dub=False):
        data = self._episode_data(title_or_id, episode)
        audio = data["audio_languages"]
        subtitle_url = self._english_subtitle(data["config"])

        if dub:
            if "english" not in audio:
                raise RuntimeError("AniZone no ofrece audio inglés para este episodio.")
            audio_lang = self._AUDIO_ALIASES["english"]
        else:
            if not subtitle_url:
                raise RuntimeError("AniZone no ofrece subtítulos en inglés para este episodio.")
            preferred = next(
                (name for name in ("japanese", "korean", "chinese") if name in audio),
                next((name for name in audio if name != "english"), "english"),
            )
            audio_lang = self._AUDIO_ALIASES.get(preferred, "")

        ext, protocol = infer_stream_metadata(data["src"], {"ext": "m3u8", "protocol": "m3u8_native"})
        return {
            "url": data["src"],
            "referer": data["episode_url"],
            "extractor": self.site_name,
            "format_id": "anizone-varyg",
            "ext": ext or "m3u8",
            "protocol": protocol or "m3u8_native",
            "episode_url": data["episode_url"],
            "series_url": f"{self.base_url}/anime/{data['slug']}",
            "server_id": "varyg",
            "candidate_id": "anizone:varyg",
            "server_label": "VARYG",
            "source": self.site_name,
            "audio_lang": audio_lang,
            "subtitle_url": "" if dub else subtitle_url,
            "subtitle_lang": "" if dub else "en",
        }

    def get_episode(self, title_or_id, episode, dub=False):
        return self._result_for_mode(title_or_id, episode, dub=dub)

    def list_episode_servers(self, title_or_id, episode, dub=False):
        result = self._result_for_mode(title_or_id, episode, dub=dub)
        return [
            ServerCandidate(
                candidate_id=result["candidate_id"],
                source=self.site_name,
                server_id=result["server_id"],
                server_label=result["server_label"],
                iframe_url=result["episode_url"],
                direct_url=result["url"],
                referer=result["referer"],
                format_id=result["format_id"],
                ext=result["ext"],
                protocol=result["protocol"],
                priority=1,
                status="resolved",
            )
        ]

    def resolve_episode_server(self, title_or_id, episode, server_id, dub=False):
        if server_id not in {"auto", "varyg", "anizone:varyg"}:
            raise ValueError(f"Servidor no disponible para este episodio: {server_id}")
        return self._result_for_mode(title_or_id, episode, dub=dub)

    def extract(self, url, match=None):
        if match is None:
            match = re.match(self._VALID_URL, url)
        if not match:
            raise ValueError("URL de AniZone no válida.")
        return self._result_for_mode(
            _source_id(self.site_name, match.group("anime_id")),
            match.group("ep_no"),
            dub=False,
        )