"""Miruro (miruro.cx): first English source.

Miruro serves its catalog through SvelteKit pages that render without a
browser challenge. Each episode page lists tracks (``ssub`` softsub,
``sub`` hardsub, ``dub``), each with servers that carry their own
``Referer``/``Origin`` headers and HLS streams. No subprocess: this module
must run unchanged on Android (Chaquopy).
"""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request

from .base import MAX_PAGE_BYTES, BaseAnimeExtractor, ServerCandidate, _safe_url, _split_source_id
from .safety import read_limited
from .miruro_parse import (
    is_cloudflare_challenge,
    parse_episode_numbers,
    parse_search_items,
    parse_tracks,
)

_MAX_SERVERS_PER_TRACK = 6
_PLAYLIST_TIMEOUT = 4.0


class MiruroExtractor(BaseAnimeExtractor):
    site_name = "miruro"
    supports_dub = True
    base_url = "https://miruro.cx"
    _VALID_URL = (
        r"https?://(?:www\.)?miruro\.cx/watch/(?P<anime_id>[^/?#]+)"
        r"(?:/[^?#]*)?\?(?:.*&)?ep=(?P<ep_no>[0-9.]+)"
    )

    # -- pages -------------------------------------------------------------

    def _fetch_page(self, url):
        request = urllib.request.Request(
            url, headers={"User-Agent": self.user_agent, "Accept": "text/html"}
        )
        try:
            with self.opener.open(request, timeout=self.request_timeout) as response:
                return read_limited(response, MAX_PAGE_BYTES).decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as exc:
            # Cloudflare challenges arrive as 403/503 with an HTML body.
            body = exc.read(65536).decode("utf-8", errors="ignore") if exc.fp else ""
            if is_cloudflare_challenge(body):
                return body
            raise RuntimeError(f"Miruro no respondió (HTTP {exc.code}).") from exc
        except Exception as exc:
            raise RuntimeError(f"Miruro no respondió: {exc}") from exc

    def _page(self, url):
        page = self._fetch_page(url)
        if is_cloudflare_challenge(page):
            raise RuntimeError("Miruro bloqueó la petición (Cloudflare).")
        if not page.strip():
            raise RuntimeError("Miruro no respondió (página vacía).")
        return page

    def _watch_url(self, miruro_id, episode):
        return f"{self.base_url}/watch/{miruro_id}/x?ep={episode}"

    def _miruro_id(self, title_or_id, dub=False):
        value = str(title_or_id or "").strip()
        source, identifier = _split_source_id(value)
        if source == self.site_name:
            return identifier
        match = re.match(r"https?://(?:www\.)?miruro\.cx/watch/([^/?#]+)", value)
        if match:
            return match.group(1)
        matches = self.search(value, dub=dub)
        if not matches:
            raise RuntimeError(f"Miruro no encontró «{value}».")
        return matches[0]["id"].split(":", 1)[1]

    # -- catalog -----------------------------------------------------------

    def search(self, title, dub=False):
        query = urllib.parse.urlencode({"q": str(title)})
        items = parse_search_items(self._page(f"{self.base_url}/search?{query}"))
        if dub:
            items = [item for item in items if item["dub_episodes"] > 0]
        return items

    def list_episodes(self, title_or_id, dub=False):
        miruro_id = self._miruro_id(title_or_id, dub=dub)
        return parse_episode_numbers(self._page(self._watch_url(miruro_id, 1)))

    # -- streams -----------------------------------------------------------

    def _playlist_ok(self, server):
        headers = {"User-Agent": self.user_agent, "Accept": "*/*"}
        if server.referer:
            headers["Referer"] = server.referer
        if server.origin:
            headers["Origin"] = server.origin
        request = urllib.request.Request(server.hls_url, headers=headers)
        try:
            with self.opener.open(request, timeout=_PLAYLIST_TIMEOUT) as response:
                head = response.read(64)
        except Exception as exc:
            self._log(f"[miruro] {server.name} no respondió ({_safe_url(server.hls_url)}): {exc}")
            return False
        return head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"#EXTM3U")

    @staticmethod
    def _track_order(dub):
        return ("dub",) if dub else ("ssub", "sub")

    def _tracks(self, title_or_id, episode, dub):
        miruro_id = self._miruro_id(title_or_id, dub=dub)
        episode = str(episode)
        episode_url = self._watch_url(miruro_id, episode)
        tracks = parse_tracks(self._page(episode_url))
        ordered = [(name, tracks[name]) for name in self._track_order(dub) if tracks.get(name)]
        if not ordered:
            if dub:
                raise RuntimeError("Miruro no ofrece doblaje inglés para este episodio.")
            raise RuntimeError("Miruro no ofrece subtítulos en inglés para este episodio.")
        return miruro_id, episode_url, ordered

    def _result(self, miruro_id, episode_url, server, dub):
        # Dubbed audio plays without forced English subtitles.
        subtitle_url = "" if dub else server.subtitle_url
        return {
            "url": server.hls_url,
            "referer": server.referer,
            "origin": server.origin,
            "extractor": self.site_name,
            "format_id": "miruro-hls",
            "ext": "m3u8",
            "protocol": "m3u8_native",
            "episode_url": episode_url,
            "series_url": self._watch_url(miruro_id, 1),
            "server_id": server.name,
            "candidate_id": f"{self.site_name}:{server.name}",
            "server_label": server.name,
            "source": self.site_name,
            "audio_lang": "en" if dub else "ja",
            "subtitle_url": subtitle_url,
            "subtitle_lang": "en" if subtitle_url else "",
        }

    def get_episode(self, title_or_id, episode, dub=False):
        miruro_id, episode_url, ordered = self._tracks(title_or_id, episode, dub)
        for _, servers in ordered:
            for server in servers[:_MAX_SERVERS_PER_TRACK]:
                if self._playlist_ok(server):
                    return self._result(miruro_id, episode_url, server, dub)
        raise RuntimeError("Miruro: ningún servidor respondió.")

    def list_episode_servers(self, title_or_id, episode, dub=False):
        # Only the preferred track: softsub servers when there are any.
        miruro_id, episode_url, ordered = self._tracks(title_or_id, episode, dub)
        _, servers = ordered[0]
        candidates = []
        for priority, server in enumerate(servers[:_MAX_SERVERS_PER_TRACK], start=1):
            candidates.append(ServerCandidate(
                candidate_id=f"{self.site_name}:{server.name}",
                source=self.site_name,
                server_id=server.name,
                server_label=server.name,
                iframe_url=episode_url,
                direct_url=server.hls_url,
                referer=server.referer,
                format_id="miruro-hls",
                ext="m3u8",
                protocol="m3u8_native",
                priority=priority,
                status="available",
            ))
        return candidates

    def resolve_episode_server(self, title_or_id, episode, server_id, dub=False):
        wanted = str(server_id)
        prefix = f"{self.site_name}:"
        if wanted.startswith(prefix):
            wanted = wanted[len(prefix):]
        if wanted == "auto":
            return self.get_episode(title_or_id, episode, dub=dub)
        miruro_id, episode_url, ordered = self._tracks(title_or_id, episode, dub)
        for _, servers in ordered:
            for server in servers:
                if server.name == wanted:
                    return self._result(miruro_id, episode_url, server, dub)
        raise ValueError(f"Servidor no disponible para este episodio: {server_id}")

    def extract(self, url, match=None):
        if match is None:
            match = re.match(self._VALID_URL, url)
        if not match:
            raise ValueError("URL de Miruro no válida.")
        return self.get_episode(
            f"{self.site_name}:{match.group('anime_id')}", match.group("ep_no"), dub=False
        )
