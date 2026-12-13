import concurrent.futures
import html
import json
import os
import re
import shutil
import subprocess
import urllib.parse
from dataclasses import replace
from html.parser import HTMLParser

from .base import (
    BaseAnimeExtractor,
    ServerCandidate,
    _clean_text,
    _safe_url,
    _source_id,
    _split_source_id,
    infer_stream_metadata,
)


class _AniDBBrowseParser(HTMLParser):
    """Parse AniDB browse cards without depending on CSS class ordering."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current = None
        self.results = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and self.current is None:
            href = html.unescape(attrs.get("href", ""))
            if re.search(
                r"(?:^|/)anime/[a-z0-9-]+-[0-9]+(?:[/?#]|$)",
                href,
                re.I,
            ):
                self.current = {
                    "href": href,
                    "title": attrs.get("title", ""),
                    "parts": [],
                    "image_alt": "",
                    "image": "",
                }
                return
        if self.current is None:
            return
        if tag == "img":
            alt = attrs.get("alt", "")
            if alt and not self.current.get("image_alt"):
                self.current["image_alt"] = alt
            if attrs.get("src"):
                self.current["image"] = html.unescape(attrs["src"])

    def handle_endtag(self, tag):
        # The anime card itself is an anchor. HTML void elements such as <img>
        # do not emit end tags, so generic depth counting is incorrect here.
        if self.current is None or tag != "a":
            return
        title = _clean_text(
            self.current["title"] or self.current.get("image_alt") or " ".join(self.current["parts"])
        )
        if title:
            self.results.append(
                (self.current["href"], title, self.current["image"])
            )
        self.current = None

    def handle_data(self, data):
        if self.current is not None and _clean_text(data):
            self.current["parts"].append(data)


class AniDBExtractor(BaseAnimeExtractor):
    """AniDB.app extractor using the site's current public frontend routes."""

    site_name = "anidb"
    supports_dub = True
    base_url = "https://anidb.app"
    _VALID_URL = (
        r"https?://(?:www\.)?anidb\.app/anime/"
        r"(?P<anime_id>[a-z0-9-]+-[0-9]+)/?$"
    )

    _SUB_CODES = ("sub", "jpn", "ja", "jp", "japanese")
    _DUB_CODES = ("dub", "eng", "en", "english")
    _BROWSER_CURLS = (
        "curl_firefox135",
        "curl_chrome136",
        "curl_chrome116",
        "curl_ff117",
        "curl_safari260_ios",
    )

    def __init__(self):
        super().__init__()
        self.request_timeout = float(os.getenv("ANIMUX_ANIDB_TIMEOUT", "15"))
        self._episodes_cache = {}
        self._languages_cache = {}
        self._browse_cache = {}

    @staticmethod
    def _cloudflare_blocked(body):
        lowered = str(body or "").casefold()
        return any(
            marker in lowered
            for marker in (
                "just a moment",
                "cf-chl-",
                "challenge-platform",
                "/cdn-cgi/challenge-platform/",
                "need_captcha",
            )
        )

    @staticmethod
    def _browser_curl():
        for candidate in AniDBExtractor._BROWSER_CURLS:
            found = shutil.which(candidate)
            if found:
                return found
        return ""

    @staticmethod
    def _curl_cffi_cli():
        candidates = []
        if os.path.exists("/opt/homebrew/bin/curl-cffi"):
            candidates.append("/opt/homebrew/bin/curl-cffi")
        found = shutil.which("curl-cffi")
        if found:
            candidates.append(found)
        for value in candidates:
            if value and os.access(value, os.X_OK):
                return value
        return ""

    def _debug_http(self, message):
        if os.getenv("ANIMUX_ANIDB_DEBUG", "0") == "1":
            self._log(f"[anidb][debug] {message}")

    def _subprocess_text(self, command):
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self.request_timeout + 3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return proc.stdout if proc.returncode == 0 or proc.stdout else ""

    def _http_get(self, url, referer=None):
        """Fetch AniDB while keeping browser and fetch requests realistic.

        AniDB protects the full browse page more aggressively than its frontend
        fetch endpoints.  Browser-impersonating transports are preferred; plain
        curl/urllib are only fallbacks.  For same-origin JSON/suggestion fetches,
        mirror the headers generated by the site's own JavaScript instead of
        overriding curl-cffi's browser navigation headers globally.
        """
        path = urllib.parse.urlsplit(url).path
        is_fetch = path.startswith("/api/frontend/") or path.startswith("/search/suggestions")
        request_headers = []
        if referer:
            request_headers.append(f"Referer:{referer}")
        if is_fetch:
            request_headers.extend((
                "Accept:*/*",
                "Sec-Fetch-Dest:empty",
                "Sec-Fetch-Mode:cors",
                "Sec-Fetch-Site:same-origin",
            ))

        saw_challenge = []

        browser_curl = self._browser_curl()
        if browser_curl:
            command = [
                browser_curl,
                "-sL",
                "--max-time",
                str(int(self.request_timeout)),
            ]
            # Let curl-impersonate provide its own matching User-Agent/headers.
            for header in request_headers:
                command.extend(["-H", header])
            command.append(url)
            body = self._subprocess_text(command)
            if body and not self._cloudflare_blocked(body):
                self._debug_http(f"ok via {browser_curl.rsplit('/', 1)[-1]}: {path}")
                return body
            if self._cloudflare_blocked(body):
                name = browser_curl.rsplit("/", 1)[-1]
                self._debug_http(f"Cloudflare via {name}: {path}")
                saw_challenge.append(name)

        curl_cffi = self._curl_cffi_cli()
        if curl_cffi:
            requested = os.getenv("ANIMUX_CURL_CFFI_IMPERSONATE", "chrome").strip() or "chrome"
            profiles = [requested]
            # A second browser fingerprint is useful on macOS when Cloudflare
            # treats one profile differently.  Never retry a user-forced profile.
            if "ANIMUX_CURL_CFFI_IMPERSONATE" not in os.environ and requested == "chrome":
                profiles.append("safari")
            for profile in profiles:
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
                command.extend(request_headers)
                body = self._subprocess_text(command)
                if body and not self._cloudflare_blocked(body):
                    self._debug_http(f"ok via curl-cffi/{profile}: {path}")
                    return body
                if self._cloudflare_blocked(body):
                    self._debug_http(f"Cloudflare via curl-cffi/{profile}: {path}")
                    saw_challenge.append(f"curl-cffi/{profile}")
                elif not body:
                    self._debug_http(f"empty/error via curl-cffi/{profile}: {path}")

        curl = shutil.which("curl")
        if curl:
            command = [
                curl,
                "-sL",
                "-A",
                self.user_agent,
                "--max-time",
                str(int(self.request_timeout)),
            ]
            for header in request_headers:
                command.extend(["-H", header])
            command.append(url)
            body = self._subprocess_text(command)
            if body and not self._cloudflare_blocked(body):
                self._debug_http(f"ok via curl: {path}")
                return body
            if self._cloudflare_blocked(body):
                self._debug_http(f"Cloudflare via curl: {path}")
                saw_challenge.append("curl")

        # Standard-library fallback keeps unit tests/minimal environments usable.
        headers = {}
        for header in request_headers:
            if ":" in header:
                key, value = header.split(":", 1)
                headers[key] = value
        try:
            body = super()._request_text(url, headers=headers or None, referer=referer)
        except Exception:
            body = ""
        if body and not self._cloudflare_blocked(body):
            return body
        if self._cloudflare_blocked(body):
            saw_challenge.append("urllib")

        if saw_challenge:
            transports = ", ".join(dict.fromkeys(saw_challenge))
            raise RuntimeError(
                "AniDB fue bloqueado por Cloudflare "
                f"({transports})."
            )
        raise RuntimeError("AniDB no devolvió contenido para la solicitud.")

    @staticmethod
    def _slug_from_value(value):
        source, identifier = _split_source_id(value)
        if source and source != "anidb":
            raise ValueError(f"El identificador pertenece a {source}.")
        value = str(identifier or "").strip()
        if value.startswith("http"):
            path = urllib.parse.urlsplit(value).path.rstrip("/")
            match = re.search(r"/anime/([a-z0-9-]+-[0-9]+)$", path, re.I)
            if not match:
                raise ValueError("URL de AniDB no válida.")
            return match.group(1).lower()
        if re.fullmatch(r"[a-z0-9-]+-[0-9]+", value, re.I):
            return value.lower()
        return ""

    @staticmethod
    def _numeric_id(slug):
        match = re.search(r"-([0-9]+)$", str(slug or ""))
        if not match:
            raise ValueError("El identificador de AniDB no contiene ID numérico.")
        return match.group(1)

    @staticmethod
    def _number_text(value):
        if value is None:
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        text = str(value).strip()
        return re.sub(r"\.0+$", "", text)

    @staticmethod
    def _parse_json(body):
        try:
            return json.loads(body)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None

    def _parse_browse(self, page):
        parser = _AniDBBrowseParser()
        try:
            parser.feed(page or "")
        except Exception as exc:
            self._log(f"[anidb][Aviso] HTML de búsqueda incompleto: {exc}")

        results = []
        seen = set()
        for href, title, image in parser.results:
            absolute = urllib.parse.urljoin(self.base_url, href)
            match = re.search(r"/anime/([a-z0-9-]+-[0-9]+)(?:[/?#]|$)", absolute, re.I)
            if not match:
                continue
            slug = match.group(1).lower()
            if slug in seen:
                continue
            seen.add(slug)
            results.append({
                "id": _source_id(self.site_name, slug),
                "title": _clean_text(title),
                "total_episodes": 0,
                "extractor": self.site_name,
                "url": f"{self.base_url}/anime/{slug}",
                "cover_url": urllib.parse.urljoin(self.base_url, image) if image else "",
            })
        return results

    def _parse_suggestions(self, body):
        data = self._parse_json(body)
        if data is None:
            return []
        results = []
        seen = set()

        def add(title, href=None, slug=None, ident=None, image=""):
            title = _clean_text(str(title or ""))
            value = str(href or slug or "").strip()
            if slug and ident and str(ident).isdigit() and not re.search(r"-[0-9]+$", value):
                value = f"{value.rstrip('/')}-{ident}"
            match = re.search(r"(?:^|/)anime/([a-z0-9-]+-[0-9]+)(?:[/?#]|$)", value, re.I)
            if not match:
                match = re.fullmatch(r"([a-z0-9-]+-[0-9]+)", value, re.I)
            if not match or not title:
                return
            item_slug = match.group(1).lower()
            if item_slug in seen:
                return
            seen.add(item_slug)
            results.append({
                "id": _source_id(self.site_name, item_slug),
                "title": title,
                "total_episodes": 0,
                "extractor": self.site_name,
                "url": f"{self.base_url}/anime/{item_slug}",
                "cover_url": str(image or ""),
            })

        def walk(value):
            if isinstance(value, dict):
                title = next((value.get(k) for k in ("title", "name", "label", "text") if value.get(k)), "")
                href = next((value.get(k) for k in ("url", "href", "path", "link") if value.get(k)), "")
                slug = value.get("slug", "")
                ident = value.get("id", "")
                image = next((value.get(k) for k in ("image", "poster", "cover") if value.get(k)), "")
                if title and (href or slug):
                    add(title, href=href, slug=slug, ident=ident, image=image)
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(data)
        return results

    def _episode_records(self, title_or_id):
        slug = self._slug_from_value(title_or_id)
        if not slug:
            matches = self.search(str(title_or_id))
            if not matches:
                return []
            slug = self._slug_from_value(matches[0]["id"])
        if slug in self._episodes_cache:
            return list(self._episodes_cache[slug])

        numeric_id = self._numeric_id(slug)
        body = self._http_get(
            f"{self.base_url}/api/frontend/anime/{numeric_id}/episodes",
            referer=f"{self.base_url}/anime/{slug}",
        )
        data = self._parse_json(body)
        if isinstance(data, dict):
            records = data.get("episodes") or []
        elif isinstance(data, list):
            records = data
        else:
            records = []

        cleaned = []
        for item in records:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            number = self._number_text(item.get("number"))
            if not number:
                continue
            cleaned.append({
                "id": str(item["id"]),
                "number": number,
                "number2": self._number_text(item.get("number2")),
                "filler": bool(item.get("filler")),
            })
        cleaned.sort(key=lambda item: self._episode_sort_key(item["number"]))
        self._episodes_cache[slug] = cleaned
        return list(cleaned)

    @staticmethod
    def _episode_sort_key(value):
        try:
            return (0, float(value))
        except (TypeError, ValueError):
            return (1, str(value))

    def _episode_map(self, title_or_id):
        mapping = {}
        for item in self._episode_records(title_or_id):
            start = item["number"]
            mapping.setdefault(start, item["id"])
            end = item.get("number2") or ""
            try:
                a = float(start)
                b = float(end) if end else a
            except ValueError:
                continue
            if a.is_integer() and b.is_integer() and b > a and b - a <= 12:
                for number in range(int(a), int(b) + 1):
                    mapping.setdefault(str(number), item["id"])
        return mapping

    def _languages(self, episode_id, referer=""):
        key = str(episode_id)
        if key in self._languages_cache:
            return list(self._languages_cache[key])
        body = self._http_get(
            f"{self.base_url}/api/frontend/episode/{episode_id}/languages",
            referer=referer or self.base_url,
        )
        data = self._parse_json(body)
        if isinstance(data, dict):
            values = data.get("languages") or []
        elif isinstance(data, list):
            values = data
        else:
            values = []
        languages = []
        for item in values:
            if not isinstance(item, dict):
                continue
            code = _clean_text(str(item.get("code") or item.get("language") or "")).casefold()
            embed_url = html.unescape(str(item.get("embed_url") or item.get("embedUrl") or "")).replace("\\/", "/")
            if code and embed_url:
                languages.append({"code": code, "embed_url": embed_url})
        self._languages_cache[key] = languages
        return list(languages)

    def _language_for_mode(self, episode_id, dub=False, referer=""):
        languages = self._languages(episode_id, referer=referer)
        aliases = self._DUB_CODES if dub else self._SUB_CODES
        for alias in aliases:
            for item in languages:
                if item["code"] == alias:
                    return item
        return None

    def search(self, title, dub=False):
        query = _clean_text(str(title or ""))
        if not query:
            return []
        encoded = urllib.parse.quote(query, safe="")

        # The site's own live-search widget calls /search/suggestions and treats
        # the response as HTML (res.text()), so prefer that lightweight route.
        # It is also less expensive than loading the complete /browse page.
        results = []
        errors = []
        suggestion_url = f"{self.base_url}/search/suggestions?q={encoded}"
        try:
            suggestion_page = self._http_get(
                suggestion_url,
                referer=f"{self.base_url}/browse",
            )
            # Current endpoint returns an HTML fragment containing anchors with
            # data-search-item.  _parse_browse deliberately ignores CSS classes
            # and therefore parses both full cards and suggestion rows.
            results = self._parse_browse(suggestion_page)
            if not results:
                # Keep JSON compatibility in case the endpoint changes again.
                results = self._parse_suggestions(suggestion_page)
        except RuntimeError as exc:
            errors.append(str(exc))

        if not results:
            try:
                page = self._http_get(
                    f"{self.base_url}/browse?q={encoded}",
                    referer=self.base_url,
                )
                results = self._parse_browse(page)
            except RuntimeError as exc:
                errors.append(str(exc))

        if not results:
            if errors:
                raise RuntimeError(errors[-1])
            return []

        # Fill the episode count for the visible results without making it a
        # hard dependency of search.  AniDB suggestions do not include the
        # count, but /api/frontend/anime/<id>/episodes does.  Limit the fan-out
        # so search stays light and Cloudflare failures only affect the suffix.
        visible = results[:20]
        if os.getenv("ANIMUX_ANIDB_SEARCH_COUNTS", "1") != "0":
            probe_limit = max(1, int(os.getenv("ANIMUX_ANIDB_COUNT_LIMIT", "8")))
            targets = visible[:probe_limit]

            def enrich(item):
                try:
                    records = self._episode_records(item["id"])
                except Exception:
                    return item
                numeric = {
                    record.get("number", "")
                    for record in records
                    if re.fullmatch(r"\d+(?:\.\d+)?", str(record.get("number", "")))
                }
                if numeric:
                    item = dict(item)
                    item["total_episodes"] = len(numeric)
                return item

            if targets:
                with concurrent.futures.ThreadPoolExecutor(
                    max_workers=min(3, len(targets))
                ) as executor:
                    enriched = list(executor.map(enrich, targets))
                visible[:len(enriched)] = enriched
        return visible

    def list_episodes(self, title_or_id, dub=False):
        mapping = self._episode_map(title_or_id)
        if not mapping:
            return []
        # Filter out episodes that definitively do not offer the requested mode.
        # To avoid one request per episode during browsing, check mode lazily on
        # playback; the API's episode list remains the canonical list here.
        return sorted(mapping, key=self._episode_sort_key)

    def _episode_server_context(self, title_or_id, episode, dub=False):
        slug = self._slug_from_value(title_or_id)
        if not slug:
            matches = self.search(str(title_or_id), dub=dub)
            if not matches:
                raise RuntimeError(f"AniDB no encontró {title_or_id!r}.")
            slug = self._slug_from_value(matches[0]["id"])
        mapping = self._episode_map(_source_id(self.site_name, slug))
        episode_key = self._number_text(episode)
        episode_id = mapping.get(episode_key)
        if not episode_id:
            raise RuntimeError(f"AniDB no encontró el episodio {episode_key}.")

        series_url = f"{self.base_url}/anime/{slug}"
        selected = self._language_for_mode(
            episode_id, dub=dub, referer=series_url
        )
        if not selected:
            mode_label = "doblaje inglés" if dub else "subtítulos en inglés"
            raise RuntimeError(
                f"AniDB no ofrece {mode_label} para el episodio {episode_key}."
            )
        label = "AniDB Dub" if dub else "AniDB Sub"
        return {
            "episode_url": series_url,
            "iframe_urls": [(selected["embed_url"], label)],
            "server_labels": [label],
            "episode_id": episode_id,
            "embed_url": selected["embed_url"],
        }

    @staticmethod
    def _decode_embed_candidate(value):
        value = html.unescape(str(value or ""))
        value = value.replace("\\/", "/").replace("\\u002F", "/")
        value = value.replace("\\u0026", "&").replace("\\u003D", "=")
        return value.strip()

    def _media_candidates_from_embed(self, page, embed_url):
        patterns = (
            r"\bfile\s*:\s*['\"]([^'\"]+)['\"]",
            r"['\"]file['\"]\s*:\s*['\"]([^'\"]+)['\"]",
            r"\bsrc\s*:\s*['\"]([^'\"]+\.(?:m3u8|mp4)[^'\"]*)['\"]",
            r"['\"](?:hls|url|source)['\"]\s*:\s*['\"]([^'\"]+\.(?:m3u8|mp4)[^'\"]*)['\"]",
            r"<source[^>]+src=['\"]([^'\"]+)['\"]",
            r"(https?:\\?/\\?/[^\"'<> ]+\.(?:m3u8|mp4)[^\"'<> ]*)",
        )
        found = []
        seen = set()
        if re.search(r"\.(?:m3u8|mp4)(?:[?#]|$)", embed_url, re.I):
            found.append(embed_url)
            seen.add(embed_url)
        for pattern in patterns:
            for match in re.finditer(pattern, page or "", re.I):
                value = self._decode_embed_candidate(match.group(1))
                if not value:
                    continue
                absolute = urllib.parse.urljoin(embed_url, value)
                if absolute not in seen:
                    seen.add(absolute)
                    found.append(absolute)
        return found

    def _hls_formats(self, master_url, referer):
        playlist = self._http_get(master_url, referer=referer)
        if not playlist or not playlist.lstrip().startswith("#EXTM3U"):
            return []
        lines = [line.strip() for line in playlist.splitlines()]
        formats = []
        for index, line in enumerate(lines):
            if not line.startswith("#EXT-X-STREAM-INF"):
                continue
            next_uri = ""
            for candidate in lines[index + 1:]:
                if not candidate or candidate.startswith("#"):
                    continue
                next_uri = candidate
                break
            if not next_uri:
                continue
            height = 0
            match = re.search(r"RESOLUTION=\d+x(\d+)", line, re.I)
            if match:
                height = int(match.group(1))
            bandwidth = 0
            match = re.search(r"BANDWIDTH=(\d+)", line, re.I)
            if match:
                bandwidth = int(match.group(1))
            formats.append({
                "url": urllib.parse.urljoin(master_url, next_uri),
                "height": height,
                "bandwidth": bandwidth,
                "quality": f"{height}p" if height else "",
            })
        if not formats:
            return [{"url": master_url, "height": 0, "bandwidth": 0, "quality": "best"}]
        formats.sort(key=lambda item: (item["height"], item["bandwidth"]), reverse=True)
        return formats

    def _resolve_embed(self, embed_url, referer):
        page = self._http_get(embed_url, referer=referer)
        if not page:
            raise RuntimeError("AniDB no pudo abrir el reproductor del episodio.")
        candidates = self._media_candidates_from_embed(page, embed_url)
        for candidate in candidates:
            if ".m3u8" in urllib.parse.urlsplit(candidate).path.lower():
                formats = self._hls_formats(candidate, referer=embed_url)
                if formats:
                    return formats[0]["url"], formats[0].get("quality", "best"), embed_url
            elif re.search(r"\.mp4(?:[?#]|$)", candidate, re.I):
                return candidate, "best", embed_url

        ytdlp = self._get_url_via_ytdlp(embed_url, referer=referer)
        if ytdlp:
            return ytdlp, "best", embed_url
        raise RuntimeError(
            "AniDB encontró el reproductor, pero no pudo extraer un flujo HLS/MP4."
        )

    def _resolve_server_candidate(self, candidate, context):
        direct_url, quality, chosen_referer = self._resolve_embed(
            candidate.iframe_url,
            context["episode_url"],
        )
        ext, protocol = infer_stream_metadata(direct_url)
        return replace(
            candidate,
            direct_url=direct_url,
            referer=chosen_referer,
            format_id=f"anidb-{candidate.server_id}",
            ext=ext or ("m3u8" if ".m3u8" in direct_url else ""),
            protocol=protocol or ("m3u8_native" if ".m3u8" in direct_url else "https"),
            quality=quality,
            status="resolved",
        )

    def get_episode(self, title_or_id, episode, dub=False):
        context = self._episode_server_context(title_or_id, episode, dub=dub)
        candidates = self._server_candidates(
            context["iframe_urls"],
            context["episode_url"],
            label_hints=context.get("server_labels"),
        )
        if not candidates:
            raise RuntimeError("AniDB no expuso un reproductor para el episodio.")
        resolved = self._resolve_server_candidate(candidates[0], context)
        return {
            "url": resolved.direct_url,
            "referer": resolved.referer,
            "extractor": self.site_name,
            "format_id": resolved.format_id,
            "ext": resolved.ext,
            "protocol": resolved.protocol,
            "quality": resolved.quality,
            "server_id": resolved.server_id,
            "candidate_id": resolved.candidate_id,
            "server_label": resolved.server_label,
            "source": self.site_name,
        }

    def extract(self, url, match=None):
        raise ValueError(
            "Una URL de serie de AniDB necesita un número de episodio. "
            "Usa el comando 'episode' del extractor."
        )
