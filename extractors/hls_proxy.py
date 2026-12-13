"""Local HLS prefetch proxy.

Many anime CDNs cap the speed of each connection well below a stream's
bitrate, while the player's HLS demuxer downloads one segment at a time.  This
proxy sits between the player and the CDN on 127.0.0.1: it rewrites playlists
so every URI points at itself and, when segment N is requested, downloads
N..N+ahead concurrently.  Bytes are passed through untouched, so quality is
identical to playing the upstream URL directly.

Nothing is written to disk; segments live in memory only inside a small
window around the playback position.
"""

from __future__ import annotations

import concurrent.futures
import hmac
import http.server
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request

from .safety import (
    HttpOnlyRedirectHandler,
    http_only_opener,
    is_private_host,
    is_safe_http_url,
    read_limited,
)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
_MEDIA_EXTENSIONS = {
    ".ts", ".m4s", ".mp4", ".aac", ".m4a", ".m4v", ".mp3", ".vtt",
    ".webvtt", ".key", ".bin",
}
_PLAYLIST_TAGS = {"#EXT-X-MEDIA", "#EXT-X-I-FRAME-STREAM-INF"}
_CONTENT_TYPES = {
    "playlist": "application/vnd.apple.mpegurl",
    "segment": "video/mp2t",
    "raw": "application/octet-stream",
}


class _Entry:
    __slots__ = ("url", "kind", "playlist", "index")

    def __init__(self, url, kind, playlist=None, index=0):
        self.url = url
        self.kind = kind
        self.playlist = playlist
        self.index = index


class HlsPrefetchProxy:
    def __init__(
        self,
        url,
        referer="",
        *,
        origin="",
        workers=6,
        ahead=8,
        idle_timeout=900.0,
        timeout=30.0,
        retries=3,
        max_playlist_bytes=8 * 1024 * 1024,
        max_segment_bytes=64 * 1024 * 1024,
    ):
        self.upstream_url = url
        self.referer = referer or ""
        self.origin = origin or ""
        self.workers = max(1, int(workers))
        self.ahead = max(0, int(ahead))
        self.idle_timeout = float(idle_timeout)
        self.timeout = float(timeout)
        self.retries = max(1, int(retries))
        self.max_playlist_bytes = int(max_playlist_bytes)
        self.max_segment_bytes = int(max_segment_bytes)
        # Playlist URIs come from the provider (untrusted, SEC-05). They may
        # point at internal hosts only if the stream itself is on one.
        self._anchor_private = is_private_host(urllib.parse.urlsplit(str(url)).hostname)
        self._redirect_handler = HttpOnlyRedirectHandler(self._upstream_allowed)
        self._opener = http_only_opener(redirect_handler=self._redirect_handler)
        # Other local processes can reach 127.0.0.1: paths carry a secret.
        self._secret = secrets.token_urlsafe(18)

        self._lock = threading.Lock()
        self._entries = []
        self._tokens = {}
        self._segments = {}
        self._futures = {}
        self._active_requests = 0
        self._last_activity = time.monotonic()
        self._stopped = threading.Event()
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.workers, thread_name_prefix="animux-hls"
        )
        self._server = None
        self.url = ""
        self._register(url, "playlist")

    # -- lifecycle -----------------------------------------------------

    @property
    def running(self):
        return not self._stopped.is_set()

    def start(self):
        handler = _make_handler(self)
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._server.daemon_threads = True
        port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{port}/{self._secret}/p/0.m3u8"
        threading.Thread(
            target=self._server.serve_forever, daemon=True,
            name="animux-hls-server",
        ).start()
        threading.Thread(
            target=self._watch_idle, daemon=True, name="animux-hls-idle"
        ).start()
        return self.url

    def stop(self):
        if self._stopped.is_set():
            return
        self._stopped.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self._executor.shutdown(wait=False)

    def wait(self):
        self._stopped.wait()

    def _watch_idle(self):
        interval = max(0.05, min(1.0, self.idle_timeout / 4))
        while not self._stopped.wait(interval):
            with self._lock:
                idle = time.monotonic() - self._last_activity
                busy = self._active_requests > 0
            if not busy and idle > self.idle_timeout:
                self.stop()

    def _touch(self, delta):
        with self._lock:
            self._active_requests += delta
            self._last_activity = time.monotonic()

    # -- registry ------------------------------------------------------

    def _register(self, url, kind, playlist=None, index=0):
        key = (url, kind, playlist, index)
        token = self._tokens.get(key)
        if token is None:
            token = len(self._entries)
            self._entries.append(_Entry(url, kind, playlist, index))
            self._tokens[key] = token
        return token

    def _local_path(self, token):
        entry = self._entries[token]
        if entry.kind == "playlist":
            return f"/p/{token}.m3u8"
        ext = os.path.splitext(urllib.parse.urlsplit(entry.url).path)[1].lower()
        if ext not in _MEDIA_EXTENSIONS:
            ext = ".ts" if entry.kind == "segment" else ".bin"
        prefix = "s" if entry.kind == "segment" else "r"
        return f"/{prefix}/{token}{ext}"

    def _entry_for_path(self, path):
        parts = path.split("?", 1)[0].strip("/").split("/")
        if len(parts) != 3 or not hmac.compare_digest(parts[0], self._secret):
            return None, None
        parts = parts[1:]
        if parts[0] not in {"p", "s", "r"}:
            return None, None
        token_text = parts[1].split(".", 1)[0]
        if not token_text.isdigit():
            return None, None
        token = int(token_text)
        with self._lock:
            if token >= len(self._entries):
                return None, None
            entry = self._entries[token]
        expected = {"p": "playlist", "s": "segment", "r": "raw"}[parts[0]]
        if entry.kind != expected:
            return None, None
        return token, entry

    # -- upstream ------------------------------------------------------

    def _upstream_allowed(self, url):
        if not is_safe_http_url(url):
            return False
        return self._anchor_private or not is_private_host(urllib.parse.urlsplit(url).hostname)

    def _fetch(self, url, limit=None):
        if not self._upstream_allowed(url):
            raise ValueError("upstream blocked: only public http(s) URLs")
        limit = self.max_segment_bytes if limit is None else limit
        headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        if self.referer:
            headers["Referer"] = self.referer
        # Only when the source asks for it: some CDNs reject any Origin.
        if self.origin:
            headers["Origin"] = self.origin
        last_error = None
        for attempt in range(self.retries):
            if self._stopped.is_set():
                raise RuntimeError("proxy stopped")
            try:
                request = urllib.request.Request(url, headers=headers)
                with self._opener.open(request, timeout=self.timeout) as response:
                    return read_limited(response, limit), response.geturl()
            except Exception as exc:  # network errors are retried
                last_error = exc
                time.sleep(min(2.0, 0.4 * (attempt + 1)))
        raise RuntimeError(f"upstream failed: {last_error}")

    # -- playlists -----------------------------------------------------

    def _rewrite_playlist(self, text, base_url, playlist_token):
        is_master = "#EXT-X-STREAM-INF" in text
        proxy_segments = not is_master and "#EXT-X-BYTERANGE" not in text
        base = self.url.rsplit("/p/", 1)[0]
        output = []
        segment_tokens = []
        with self._lock:
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if line.startswith("#") and 'URI="' in line:
                    head, rest = line.split('URI="', 1)
                    uri, tail = rest.split('"', 1)
                    absolute = urllib.parse.urljoin(base_url, uri)
                    tag = line.split(":", 1)[0]
                    kind = "playlist" if tag in _PLAYLIST_TAGS else "raw"
                    token = self._register(absolute, kind)
                    output.append(f'{head}URI="{base}{self._local_path(token)}"{tail}')
                elif line and not line.startswith("#"):
                    absolute = urllib.parse.urljoin(base_url, line)
                    if is_master:
                        token = self._register(absolute, "playlist")
                        output.append(base + self._local_path(token))
                    elif proxy_segments:
                        token = self._register(
                            absolute, "segment", playlist_token,
                            len(segment_tokens),
                        )
                        segment_tokens.append(token)
                        output.append(base + self._local_path(token))
                    else:
                        output.append(absolute)
                else:
                    output.append(raw_line)
            if segment_tokens:
                self._segments[playlist_token] = segment_tokens
        return "\n".join(output) + "\n"

    def playlist(self, token, entry):
        body, final_url = self._fetch(entry.url, self.max_playlist_bytes)
        text = body.decode("utf-8", errors="replace")
        return self._rewrite_playlist(text, final_url, token).encode("utf-8")

    # -- segments ------------------------------------------------------

    def _download(self, url):
        return self._fetch(url)[0]

    def segment(self, token, entry):
        with self._lock:
            order = self._segments.get(entry.playlist, [])
            low = entry.index - 2
            high = entry.index + self.ahead
            for other in list(self._futures):
                other_entry = self._entries[other]
                if other_entry.playlist != entry.playlist:
                    continue
                if low <= other_entry.index <= high + 2:
                    continue
                future = self._futures[other]
                if future.done() or future.cancel():
                    del self._futures[other]
            current = self._futures.get(token)
            if current is not None and not current.running() and not current.done():
                # Queued behind older prefetches (e.g. after a seek): fetch now.
                if current.cancel():
                    current = None
                    self._futures.pop(token, None)
            if current is None:
                current = concurrent.futures.Future()
                current.set_running_or_notify_cancel()
                self._futures[token] = current
                fetch_inline = True
            else:
                fetch_inline = False
            for later in order[entry.index + 1:high + 1]:
                if later not in self._futures:
                    self._futures[later] = self._executor.submit(
                        self._download, self._entries[later].url
                    )
        if fetch_inline:
            try:
                current.set_result(self._download(entry.url))
            except Exception as exc:
                current.set_exception(exc)
        try:
            return current.result(timeout=self.timeout * self.retries + 5)
        except Exception:
            with self._lock:
                if self._futures.get(token) is current:
                    del self._futures[token]
            return self._download(entry.url)

    def raw(self, token, entry):
        return self._download(entry.url)


def _make_handler(proxy):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            proxy._touch(1)
            try:
                token, entry = proxy._entry_for_path(self.path)
                if entry is None:
                    self._send(404, b"not found", "text/plain")
                    return
                try:
                    body = getattr(proxy, entry.kind)(token, entry)
                except Exception:
                    self._send(502, b"upstream error", "text/plain")
                    return
                self._send(200, body, _CONTENT_TYPES[entry.kind])
            finally:
                proxy._touch(-1)

        def _send(self, status, body, content_type):
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    return Handler


def run_proxy(url, referer="", origin="", idle_timeout=900.0, workers=6, ahead=8, out=None):
    """Start the proxy, print its local URL on one line, and block."""
    import sys

    out = out or sys.stdout
    proxy = HlsPrefetchProxy(
        url, referer, origin=origin, workers=workers, ahead=ahead,
        idle_timeout=idle_timeout,
    )
    proxy.start()
    out.write(proxy.url + "\n")
    out.flush()
    try:
        proxy.wait()
    except KeyboardInterrupt:
        proxy.stop()
    return 0
