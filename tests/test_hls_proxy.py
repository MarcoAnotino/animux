import http.server
import pathlib
import subprocess
import threading
import time
import unittest
import urllib.request

from extractors.hls_proxy import HlsPrefetchProxy


SEGMENTS = 12
MASTER = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Japanese",DEFAULT=YES,URI="audio/ja/playlist.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=3440800,RESOLUTION=1920x1080,AUDIO="a"
video/1080/playlist.m3u8?token=abc
"""


def media_playlist():
    lines = [
        "#EXTM3U",
        "#EXT-X-TARGETDURATION:6",
        "#EXT-X-PLAYLIST-TYPE:VOD",
        '#EXT-X-KEY:METHOD=AES-128,URI="../../keys/k.key",IV=0x01',
    ]
    for index in range(SEGMENTS):
        lines += ["#EXTINF:6.0,", f"{index:05d}.ts?token=abc"]
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def segment_body(path):
    return (path.encode() * 200)[:4096]


class Upstream(http.server.BaseHTTPRequestHandler):
    requests = []
    referers = []
    origins = []
    lock = threading.Lock()
    delay = 0.0

    def do_GET(self):
        with self.lock:
            self.requests.append(self.path)
            self.referers.append(self.headers.get("Referer", ""))
            self.origins.append(self.headers.get("Origin"))
        path = self.path.split("?", 1)[0]
        if path == "/hls/master.m3u8":
            body = MASTER.encode()
        elif path.endswith("playlist.m3u8"):
            body = media_playlist().encode()
        elif path.endswith(".key"):
            body = b"0123456789abcdef"
        elif path.endswith(".ts"):
            time.sleep(self.delay)
            body = segment_body(path)
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HlsPrefetchProxyTests(unittest.TestCase):
    def setUp(self):
        Upstream.requests = []
        Upstream.referers = []
        Upstream.origins = []
        Upstream.delay = 0.0
        self.upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        threading.Thread(target=self.upstream.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{self.upstream.server_address[1]}"
        self.master_url = f"{base}/hls/master.m3u8"
        self.proxy = HlsPrefetchProxy(
            self.master_url, referer="https://site.example/", workers=4, ahead=4
        )
        self.proxy.start()

    def tearDown(self):
        self.proxy.stop()
        self.upstream.shutdown()
        self.upstream.server_close()

    def get(self, url):
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.read()

    def local_uris(self, playlist):
        uris = []
        for line in playlist.splitlines():
            if 'URI="' in line:
                uris.append(line.split('URI="', 1)[1].split('"', 1)[0])
            elif line and not line.startswith("#"):
                uris.append(line)
        return uris

    def media_url(self):
        master = self.get(self.proxy.url).decode()
        return self.local_uris(master)[-1]

    def segment_urls(self):
        media = self.get(self.media_url()).decode()
        return [uri for uri in self.local_uris(media) if not uri.endswith(".key")]

    def upstream_segment_requests(self):
        return [path for path in Upstream.requests if ".ts" in path]

    def test_master_and_media_playlists_point_only_to_the_local_proxy(self):
        master = self.get(self.proxy.url).decode()
        media = self.get(self.media_url()).decode()
        uris = self.local_uris(master) + self.local_uris(media)
        self.assertEqual(len(uris), 2 + 1 + SEGMENTS)
        for uri in uris:
            self.assertTrue(uri.startswith("http://127.0.0.1:"), uri)

    def test_segments_and_keys_are_byte_identical_to_upstream(self):
        media = self.get(self.media_url()).decode()
        key_uri = next(uri for uri in self.local_uris(media) if uri.endswith(".key"))
        self.assertEqual(self.get(key_uri), b"0123456789abcdef")
        first = self.segment_urls()[0]
        self.assertEqual(self.get(first), segment_body("/hls/video/1080/00000.ts"))

    def test_requesting_a_segment_prefetches_the_next_ones_in_parallel(self):
        Upstream.delay = 0.3
        segments = self.segment_urls()
        started = time.monotonic()
        self.get(segments[0])
        deadline = time.monotonic() + 5
        while len(self.upstream_segment_requests()) < 5 and time.monotonic() < deadline:
            time.sleep(0.05)
        fetched = sorted(p.split("?")[0].rsplit("/", 1)[-1] for p in self.upstream_segment_requests())
        self.assertEqual(fetched, [f"{i:05d}.ts" for i in range(5)])
        # Four 0.3 s downloads after the first must overlap, not run back to back.
        for url in segments[1:5]:
            self.get(url)
        self.assertLess(time.monotonic() - started, 1.3)

    def test_prefetched_segments_are_not_downloaded_twice(self):
        segments = self.segment_urls()
        for url in segments[:6]:
            self.get(url)
        names = [p.split("?")[0] for p in self.upstream_segment_requests()]
        self.assertEqual(len(names), len(set(names)))

    def test_seeking_far_ahead_prefetches_from_the_new_position(self):
        segments = self.segment_urls()
        self.get(segments[8])
        deadline = time.monotonic() + 5
        while len(self.upstream_segment_requests()) < 4 and time.monotonic() < deadline:
            time.sleep(0.05)
        fetched = {p.split("?")[0].rsplit("/", 1)[-1] for p in self.upstream_segment_requests()}
        self.assertEqual(fetched, {f"{i:05d}.ts" for i in range(8, SEGMENTS)})

    def test_upstream_requests_keep_referer_and_query_tokens(self):
        self.get(self.segment_urls()[0])
        self.assertTrue(all(ref == "https://site.example/" for ref in Upstream.referers))
        self.assertIn("/hls/video/1080/playlist.m3u8?token=abc", Upstream.requests)
        self.assertTrue(all("token=abc" in p for p in self.upstream_segment_requests()))

    def test_origin_is_sent_only_when_given(self):
        self.get(self.segment_urls()[0])
        self.assertTrue(Upstream.origins)
        self.assertTrue(all(o is None for o in Upstream.origins))

    def test_explicit_origin_reaches_every_upstream_request(self):
        self.proxy.stop()
        self.proxy = HlsPrefetchProxy(
            self.master_url, referer="https://site.example/",
            origin="https://site.example", workers=2, ahead=2,
        )
        self.proxy.start()
        self.get(self.segment_urls()[0])
        self.assertTrue(Upstream.origins)
        self.assertTrue(all(o == "https://site.example" for o in Upstream.origins))

    def test_unknown_paths_return_404(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get(self.proxy.url.rsplit("/", 1)[0] + "/nope")
        self.assertEqual(caught.exception.code, 404)


class HlsProxyCommandTests(HlsPrefetchProxyTests):
    def setUp(self):
        super().setUp()
        self.proxy.stop()
        root = pathlib.Path(__file__).resolve().parents[1]
        self.process = subprocess.Popen(
            [str(root / "anime-extractor"), "hls-proxy",
             "--referer", "https://site.example/", "--origin", "https://site.example",
             "--idle-timeout", "30",
             self.master_url],
            stdout=subprocess.PIPE, text=True,
        )
        self.local_url = self.process.stdout.readline().strip()

    def tearDown(self):
        self.process.terminate()
        self.process.wait(timeout=5)
        self.process.stdout.close()
        self.upstream.shutdown()
        self.upstream.server_close()

    def test_command_prints_a_local_url_that_serves_the_stream(self):
        self.assertRegex(self.local_url, r"^http://127\.0\.0\.1:\d+/[A-Za-z0-9_-]{22,}/p/0\.m3u8$")
        master = self.get(self.local_url).decode()
        media_url = self.local_uris(master)[-1]
        media = self.get(media_url).decode()
        first = [u for u in self.local_uris(media) if not u.endswith(".key")][0]
        self.assertEqual(self.get(first), segment_body("/hls/video/1080/00000.ts"))
        self.assertTrue(all(ref == "https://site.example/" for ref in Upstream.referers))
        self.assertTrue(all(o == "https://site.example" for o in Upstream.origins))

    # Inherited proxy-object tests are covered above; skip them here.
    test_master_and_media_playlists_point_only_to_the_local_proxy = None
    test_segments_and_keys_are_byte_identical_to_upstream = None
    test_requesting_a_segment_prefetches_the_next_ones_in_parallel = None
    test_prefetched_segments_are_not_downloaded_twice = None
    test_seeking_far_ahead_prefetches_from_the_new_position = None
    test_upstream_requests_keep_referer_and_query_tokens = None
    test_unknown_paths_return_404 = None
    test_origin_is_sent_only_when_given = None
    test_explicit_origin_reaches_every_upstream_request = None


class HlsPrefetchProxyLifetimeTests(unittest.TestCase):
    def test_idle_proxy_stops_by_itself(self):
        proxy = HlsPrefetchProxy("http://127.0.0.1:9/master.m3u8", idle_timeout=0.3)
        proxy.start()
        deadline = time.monotonic() + 3
        while proxy.running and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(proxy.running)


if __name__ == "__main__":
    unittest.main()
