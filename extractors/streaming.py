"""Bounded, in-memory stream stability helpers.

This module never persists URLs, responses, cookies, or probe measurements.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import threading
import time
import urllib.parse
import urllib.request

from .safety import urlopen as safe_urlopen


@dataclasses.dataclass(frozen=True)
class ProbeResult:
    candidate_id: str
    ok: bool
    latency: float = 0.0
    bytes_read: int = 0
    elapsed: float = 0.0
    bytes_per_second: float = 0.0
    status: str = "error"

    @property
    def score(self):
        if not self.ok:
            return float("-inf")
        latency_penalty = min(max(self.latency, 0.0), 10.0) * 150_000
        return self.bytes_per_second - latency_penalty


def probe_stream(
    candidate_id,
    url,
    referer="",
    *,
    origin="",
    max_bytes=262_144,
    timeout=4.0,
    opener=None,
    cancel_event=None,
    clock=time.monotonic,
):
    """Read a small bounded range and measure first-byte latency and speed.

    HLS playlists are only a few KB of text, so for them the media segments
    are measured instead (see probe_hls_throughput).
    """
    if _looks_like_hls(url) and opener is None:
        started = clock()
        measured = probe_hls_throughput(
            url, referer, origin=origin, max_bytes=max_bytes, timeout=timeout
        )
        if not measured.ok:
            return ProbeResult(candidate_id, False, status="error")
        return ProbeResult(
            candidate_id,
            True,
            latency=measured.latency,
            bytes_read=measured.bytes_read,
            elapsed=max(0.0, clock() - started),
            bytes_per_second=measured.bytes_per_second,
            status="ok",
        )
    max_bytes = int(max_bytes)
    timeout = float(timeout)
    if max_bytes < 1 or max_bytes > 1_048_576:
        raise ValueError("probe max_bytes must be between 1 and 1048576")
    if timeout <= 0 or timeout > 15:
        raise ValueError("probe timeout must be between 0 and 15 seconds")
    cancel_event = cancel_event or threading.Event()
    if cancel_event.is_set():
        return ProbeResult(candidate_id, False, status="cancelled")

    request = urllib.request.Request(
        url,
        headers={
            "Range": f"bytes=0-{max_bytes - 1}",
            **({"Referer": referer} if referer else {}),
        },
    )
    open_request = opener or safe_urlopen
    started = clock()
    first_byte_at = None
    total = 0
    try:
        with open_request(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            if status >= 400:
                return ProbeResult(
                    candidate_id, False, status=f"http-{status}"
                )
            while total < max_bytes and not cancel_event.is_set():
                chunk = response.read(min(16_384, max_bytes - total))
                if not chunk:
                    break
                if first_byte_at is None:
                    first_byte_at = clock()
                total += len(chunk)
    except Exception:
        return ProbeResult(candidate_id, False, status="error")

    finished = clock()
    if cancel_event.is_set() and total == 0:
        return ProbeResult(candidate_id, False, status="cancelled")
    if first_byte_at is None or total == 0:
        return ProbeResult(candidate_id, False, status="empty")
    latency = max(0.0, first_byte_at - started)
    transfer_elapsed = max(0.001, finished - first_byte_at)
    return ProbeResult(
        candidate_id,
        True,
        latency=latency,
        bytes_read=total,
        elapsed=max(0.0, finished - started),
        bytes_per_second=total / transfer_elapsed,
        status="ok",
    )


def choose_stable_stream(
    candidates,
    *,
    max_candidates=3,
    max_workers=3,
    max_bytes=262_144,
    timeout=4.0,
    global_timeout=8.0,
    probe=probe_stream,
):
    """Return (candidate, measurements), falling back to original order."""
    selected = list(candidates)[: max(1, min(int(max_candidates), 4))]
    if not selected:
        return None, []
    cancel_event = threading.Event()
    executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, min(int(max_workers), len(selected), 3)),
        thread_name_prefix="animux-probe",
    )
    future_map = {
        executor.submit(
            probe,
            item.get("candidate_id", ""),
            item["url"],
            item.get("referer", ""),
            origin=item.get("origin", ""),
            max_bytes=max_bytes,
            timeout=timeout,
            cancel_event=cancel_event,
        ): item
        for item in selected
    }
    measurements = []
    try:
        done, not_done = concurrent.futures.wait(
            future_map, timeout=max(0.1, float(global_timeout))
        )
        for future in done:
            try:
                measurements.append(future.result())
            except Exception:
                item = future_map[future]
                measurements.append(
                    ProbeResult(
                        item.get("candidate_id", ""),
                        False,
                        status="error",
                    )
                )
        cancel_event.set()
        for future in not_done:
            future.cancel()
    finally:
        cancel_event.set()
        try:
            executor.shutdown(wait=True, cancel_futures=True)
        except TypeError:
            executor.shutdown(wait=True)

    successful = [item for item in measurements if item.ok]
    if not successful:
        return selected[0], measurements
    winner = max(successful, key=lambda item: item.score)
    return next(
        item
        for item in selected
        if item.get("candidate_id", "") == winner.candidate_id
    ), measurements


def choose_stable_quality(bytes_per_second, available):
    """Choose a sustainable height with margin; prefer 720p when doubtful."""
    heights = sorted(
        {
            int(str(value).rstrip("p"))
            for value in available
            if str(value).rstrip("p").isdigit()
        },
        reverse=True,
    )
    if not heights or not bytes_per_second or bytes_per_second <= 0:
        return None
    required_bps = {
        1080: 5_000_000 / 8,
        720: 2_500_000 / 8,
        480: 1_200_000 / 8,
        360: 700_000 / 8,
    }
    for height in heights:
        requirement = required_bps.get(height)
        if requirement is None:
            continue
        margin = bytes_per_second / requirement
        if height == 1080 and margin < 1.75 and 720 in heights:
            continue
        if margin >= 1.35:
            return f"{height}p"
    return f"{min(heights)}p"


def _looks_like_hls(url):
    return urllib.parse.urlsplit(str(url)).path.lower().endswith(".m3u8")


@dataclasses.dataclass(frozen=True)
class HlsThroughput:
    ok: bool
    bytes_per_second: float = 0.0
    required_bytes_per_second: float = 0.0
    latency: float = 0.0
    bytes_read: int = 0

    @property
    def ratio(self):
        """Download speed divided by the stream's real bitrate."""
        if not self.ok or self.required_bytes_per_second <= 0:
            return None
        return self.bytes_per_second / self.required_bytes_per_second


# A direct file says how big it is but not how long: assume a TV episode (24 min). A longer
# video (a movie) then looks more demanding than it is, so the error is on the safe side.
PROGRESSIVE_ASSUMED_SECONDS = 1440

_PROBE_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


def _probe_headers(referer, origin=""):
    headers = {"User-Agent": _PROBE_USER_AGENT, "Accept": "*/*"}
    if referer:
        headers["Referer"] = referer
    if origin:
        headers["Origin"] = origin
    return headers


def _read_playlist(url, referer, timeout, origin=""):
    request = urllib.request.Request(url, headers=_probe_headers(referer, origin))
    with safe_urlopen(request, timeout=timeout) as response:
        body = response.read(2_097_152)
        return body.decode("utf-8", errors="replace"), response.geturl()


def _best_variant(text, base_url):
    best = None
    pending = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXT-X-STREAM-INF"):
            pending = 0
            for part in line.split(":", 1)[-1].split(","):
                key, _, value = part.partition("=")
                if key.strip() == "BANDWIDTH" and value.strip().isdigit():
                    pending = int(value)
        elif line and not line.startswith("#") and pending is not None:
            if best is None or pending > best[0]:
                best = (pending, urllib.parse.urljoin(base_url, line))
            pending = None
    return best


def _media_segments(text, base_url):
    segments = []
    duration = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            try:
                duration = float(line[8:].split(",", 1)[0])
            except ValueError:
                duration = None
        elif line and not line.startswith("#") and duration:
            segments.append((duration, urllib.parse.urljoin(base_url, line)))
            duration = None
    return segments


# A probe stops early once the answer is clear: after EARLY_VERDICT_SECONDS and
# EARLY_VERDICT_BYTES, a stream already at EARLY_VERDICT_RATIO times its bitrate is smooth.
# That keeps a smooth 1080p server from losing the race to a faster 720p one only because
# it took longer to read its whole sample, and it spends less mobile data.
EARLY_VERDICT_SECONDS = 0.75
EARLY_VERDICT_BYTES = 262_144
EARLY_VERDICT_RATIO = 1.5


def _timed_out(exc):
    reason = getattr(exc, "reason", None)  # urllib wraps connect timeouts in URLError
    return isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError)


def _clearly_smooth(bytes_read, elapsed, required):
    return (
        required > 0
        and elapsed >= EARLY_VERDICT_SECONDS
        and bytes_read >= EARLY_VERDICT_BYTES
        and bytes_read / elapsed >= EARLY_VERDICT_RATIO * required
    )


def _download_segment(
    url, referer, max_bytes, deadline, clock, origin="", halt=None, progress=None,
):
    """Read up to max_bytes; stops at the deadline or when ``halt`` is set.

    ``progress(read, total)`` is called after the headers and after every chunk.
    """
    request = urllib.request.Request(
        url,
        headers={**_probe_headers(referer, origin), "Range": f"bytes=0-{max_bytes - 1}"},
    )
    started = clock()
    first_byte = None
    read = 0
    total = 0
    remaining = max(0.1, deadline - clock())
    with safe_urlopen(request, timeout=remaining) as response:
        content_range = response.headers.get("Content-Range", "")
        if "/" in content_range and content_range.rsplit("/", 1)[1].isdigit():
            total = int(content_range.rsplit("/", 1)[1])
        elif int(getattr(response, "status", 200) or 200) == 200:
            total = int(response.headers.get("Content-Length") or 0)
        if progress is not None:
            progress(read, total)
        while read < max_bytes and clock() < deadline:
            if halt is not None and halt.is_set():
                break
            chunk = response.read(min(16_384, max_bytes - read))
            if not chunk:
                break
            if first_byte is None:
                first_byte = clock()
            read += len(chunk)
            if progress is not None:
                progress(read, total)
    latency = (first_byte - started) if first_byte is not None else 0.0
    return read, total, latency


def probe_hls_throughput(
    url,
    referer="",
    *,
    origin="",
    segments=3,
    max_bytes=524_288,
    timeout=6.0,
    clock=time.monotonic,
    stop=None,
):
    """Measure parallel segment download speed against the real bitrate.

    Downloads up to ``max_bytes`` of ``segments`` consecutive segments of the
    highest-bandwidth variant at once (the prefetch proxy also downloads in
    parallel) and compares the aggregate speed to the bitrate implied by
    those segments' full sizes and durations.  Bounded by ``timeout``.
    """
    deadline = clock() + float(timeout)
    try:
        text, base_url = _read_playlist(url, referer, timeout, origin)
        variant = _best_variant(text, base_url)
        if variant is not None:
            text, base_url = _read_playlist(
                variant[1], referer, max(0.1, deadline - clock()), origin
            )
        media = _media_segments(text, base_url)
    except Exception as exc:
        if _timed_out(exc):
            # The stream's own server did not even send its playlist in time: slow, not
            # broken. Unmeasured would be accepted as is ("sin medir" on the phone, 13-dic).
            return HlsThroughput(True, bytes_per_second=0.0, required_bytes_per_second=1.0)
        return HlsThroughput(False)
    if not media or "#EXT-X-BYTERANGE" in text:
        return HlsThroughput(False)

    start = min(2, max(0, len(media) - segments))
    chosen = media[start:start + max(1, int(segments))]
    lock = threading.Lock()
    reads = [0] * len(chosen)
    totals = [0] * len(chosen)
    latencies = [None] * len(chosen)
    finished = [False] * len(chosen)
    failed = [False] * len(chosen)
    # Plain daemon threads, not a ThreadPoolExecutor: its workers are joined when Python
    # exits, so an abandoned probe would hold the CLI's extractor process open.
    halt = threading.Event()

    def work(index, seg_url):
        def report(read, total):
            with lock:
                reads[index], totals[index] = read, total
        try:
            read, total, latency = _download_segment(
                seg_url, referer, int(max_bytes), deadline, clock, origin,
                halt=halt, progress=report,
            )
            with lock:
                reads[index], totals[index], latencies[index] = read, total, latency
        except Exception as exc:
            if not _timed_out(exc):  # a timeout means "nothing arrived in time": slow, not broken
                with lock:
                    failed[index] = True
        finally:
            with lock:
                finished[index] = True

    began = clock()
    for index, (_, seg_url) in enumerate(chosen):
        threading.Thread(
            target=work, args=(index, seg_url), daemon=True, name="animux-hls-probe"
        ).start()

    def required_now():
        sized = [(totals[i], chosen[i][0]) for i in range(len(chosen)) if totals[i] > 0]
        if sized:
            return sum(size for size, _ in sized) / sum(duration for _, duration in sized)
        return variant[0] / 8 if variant is not None else 0.0

    while True:
        if stop is not None and stop.is_set():
            halt.set()
            return HlsThroughput(False)  # the race is over: nobody needs this answer
        with lock:
            done = all(finished)
            bytes_now = sum(reads)
            required = required_now()
        if done or clock() >= deadline + 1.0:
            break
        if _clearly_smooth(bytes_now, clock() - began, required):
            break
        halt.wait(0.05)
    halt.set()
    elapsed = max(0.001, clock() - began)

    with lock:
        bytes_read = sum(reads)
        required = required_now()
        every_request_failed = all(failed)
        measured_latencies = [value for value in latencies if value is not None]
    if bytes_read == 0:
        if every_request_failed:
            return HlsThroughput(False)  # refused or broken, not measured
        # The playlist answered but no segment byte arrived before the deadline: that CDN
        # cannot stream right now. Report it as measured at zero, not as "unknown",
        # because an unmeasured stream is accepted as is.
        return HlsThroughput(
            True,
            bytes_per_second=0.0,
            required_bytes_per_second=required if required > 0 else 1.0,
        )
    if required <= 0:
        return HlsThroughput(False)
    return HlsThroughput(
        True,
        bytes_per_second=bytes_read / elapsed,
        required_bytes_per_second=required,
        latency=min(measured_latencies) if measured_latencies else 0.0,
        bytes_read=bytes_read,
    )


def probe_progressive_throughput(
    url,
    referer="",
    *,
    origin="",
    max_bytes=4_194_304,
    timeout=3.0,
    clock=time.monotonic,
    stop=None,
):
    """Measure a direct file (mp4) over one connection, as the player reads it.

    The bitrate it must keep up with is the file size over PROGRESSIVE_ASSUMED_SECONDS.
    Without a known size there is nothing to compare against: not ok.
    """
    began = clock()
    deadline = began + float(timeout)
    halt = threading.Event()

    def report(read, total):
        if stop is not None and stop.is_set():
            halt.set()
        elif total > 0 and _clearly_smooth(
            read, clock() - began, total / PROGRESSIVE_ASSUMED_SECONDS
        ):
            halt.set()

    try:
        read, total, latency = _download_segment(
            url, referer, int(max_bytes), deadline, clock, origin,
            halt=halt, progress=report,
        )
    except Exception:
        return HlsThroughput(False)
    if total <= 0 or (stop is not None and stop.is_set()):
        return HlsThroughput(False)
    elapsed = max(0.001, min(clock(), deadline) - began)
    return HlsThroughput(
        True,
        bytes_per_second=read / elapsed,
        required_bytes_per_second=total / PROGRESSIVE_ASSUMED_SECONDS,
        latency=latency,
        bytes_read=read,
    )


def probe_stream_throughput(url, referer="", *, origin="", hls=True, timeout=6.0, stop=None):
    """HLS streams are measured in parallel segments, direct files over one connection.

    ``stop`` (a threading.Event) ends the measurement early: set it when nobody needs it.
    """
    if hls:
        return probe_hls_throughput(url, referer, origin=origin, timeout=timeout, stop=stop)
    return probe_progressive_throughput(url, referer, origin=origin, timeout=timeout, stop=stop)
