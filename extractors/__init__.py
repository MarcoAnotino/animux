
import concurrent.futures
import difflib
import re
import threading
import unicodedata
import urllib.parse
from dataclasses import dataclass

from .animeav1 import AnimeAV1Extractor
from .anidb import AniDBExtractor
from .anizone import AniZoneExtractor
from .miruro import MiruroExtractor
from .animefenix import AnimeFenixExtractor
from .animeflv import AnimeFLVExtractor
from .base import SUPPORTED_SOURCES, _split_source_id
from .gogoanime import GogoanimeExtractor
from .jkanime import JkanimeExtractor
from .monoschino import MonoschinoExtractor
from .tioanime import TioAnimeExtractor
import os
import queue
import sys
import time

from .streaming import (
    choose_stable_quality,
    choose_stable_stream,
    probe_stream_throughput,
)


# Spanish: AnimeAV1 moved up in 2026-12. AnimeFLV, AnimeFenix, TioAnime and MonosChinos found
# nothing for three popular series, and AnimeAV1 resolved all of them (sub and dub).
# The others stay as fallback in case they come back.
SOURCE_ORDER = {
    ("es", False): (
        "jkanime", "animeav1", "animeflv", "animefenix", "tioanime"
    ),
    ("es", True): ("animeav1", "monoschino", "animeflv"),
    ("en", False): ("miruro", "anizone", "gogoanime"),
    ("en", True): ("miruro", "anizone", "gogoanime"),
}

# Sources whose site has shut down.  Saved IDs from them (history, library)
# are resolved by title through the active sources instead of timing out.
# anidb.app now redirects every path to an app landing page (2026-12).
RETIRED_SOURCES = frozenset({"anidb"})

# A stream counts as sustainable when parallel segment downloads run at least
# this many times faster than its real bitrate.  Slower streams make the
# orchestrator try up to SPEED_FALLBACK_SOURCES more sources at the same
# quality and keep the fastest.
SUSTAINABLE_SPEED_RATIO = 1.2
SPEED_FALLBACK_SOURCES = 2
# One source's servers are resolved and measured at the same time (2026-12): the first one to
# answer is often not the one that downloads fastest. Measured on JKAnime, 13-dic night:
# its 720p server streamed at 78x while both 1080p servers stalled at 0.5-0.7x.
MAX_RACED_SERVERS = 4
SERVER_RACE_SECONDS = 8.0  # to get each server's link
SERVER_PROBE_SECONDS = 4.5  # then each one gets this long to be measured, even if it came late
# Once one server is clearly smooth, the others get this long to finish their measurement.
# A smooth one is done by then: probes stop as soon as they read 1.5x the bitrate
# (streaming.EARLY_VERDICT_*).
SMOOTH_GRACE_SECONDS = 1.5
# With a slow stream already in hand, no new source is tried after this long: searching every
# site (some time out) took 30 s on 13-dic and only found slower ones (Re:Monster ep 1: 14 s
# more, to end on the same server).
EPISODE_SEARCH_SECONDS = 8.0

SOURCE_LABELS = {
    "jkanime": "JKanime",
    "animeflv": "AnimeFLV",
    "animefenix": "AnimeFenix",
    "tioanime": "TioAnime",
    "animeav1": "AnimeAV1",
    "monoschino": "MonosChinos",
    "gogoanime": "Gogoanime",
    "anidb": "AniDB",
    "anizone": "AniZone",
    "miruro": "Miruro",
}


@dataclass(frozen=True)
class SourceCandidate:
    """Availability of one episode at one site, separate from embeds."""

    source_id: str
    source_label: str
    anime_id: str
    anime_title: str
    episode: str
    available: bool
    episode_url: str = ""
    server_count: int = 0
    status: str = "unknown"
    failure_reason: str = ""
    match_score: float | None = None

    def public_fields(self):
        def clean(value):
            value = re.sub(r"[\t\r\n]+", " ", str(value or "")).strip()
            value = re.sub(r"https?://\S+", "<redacted-url>", value)
            value = re.sub(
                r"(?i)\b(?:token|signature|auth|key)\b(?:\s*=\s*|\s+)\S+",
                "<redacted-secret>",
                value,
            )
            return value

        return (
            clean(self.source_id),
            clean(self.source_label),
            clean(self.anime_title),
            clean(self.episode),
            "1" if self.available else "0",
            clean(self.status),
            str(self.server_count),
            clean(self.failure_reason),
        )


EXTRACTOR_CLASSES = (
    JkanimeExtractor,
    AnimeFLVExtractor,
    AnimeFenixExtractor,
    TioAnimeExtractor,
    AnimeAV1Extractor,
    MonoschinoExtractor,
    AniDBExtractor,
    AniZoneExtractor,
    MiruroExtractor,
    GogoanimeExtractor,
)


def _is_hls_result(result):
    url = urllib.parse.urlsplit(str(result.get("url") or "")).path.lower()
    return url.endswith(".m3u8") or "m3u8" in str(result.get("ext") or "").lower()


def _is_web_player_result(result):
    return str(result.get("ext") or "").lower() == "html"


# Words that do not make a title another work when one title is the other plus them.
_NEUTRAL_TITLE_WORDS = frozenset({"tv", "the", "anime", "season", "temporada", "part", "1", "1st"})
_YEAR_WORD = re.compile(r"(?:19|20)[0-9]{2}")


def _adds_meaningful_words(left_tokens, right_tokens):
    """One title is the other plus words that change the work ("re", "ii", "7th", "2")."""
    if left_tokens == right_tokens or not (
        left_tokens < right_tokens or right_tokens < left_tokens
    ):
        return False
    return any(
        word not in _NEUTRAL_TITLE_WORDS and not _YEAR_WORD.fullmatch(word)
        for word in left_tokens ^ right_tokens
    )


class _SpeedSelection:
    """Pick, among resolved streams, the best one whose CDN keeps up with the video.

    accept() and consider() return True when the caller should stop and use best().
    """

    def __init__(self, probe, enabled=True):
        self._probe = probe
        self.enabled = enabled
        self._slow = []
        self._final = None

    def best(self):
        if self._final is not None:
            return self._final
        if self._slow:
            return max(self._slow, key=lambda item: item[0])[1]
        return None

    def measure(self, result, timeout=None, stop=None):
        """Measure one stream; None for a web player, which cannot be measured."""
        if _is_web_player_result(result):
            return None
        options = {"origin": result.get("origin", ""), "hls": _is_hls_result(result)}
        if timeout is not None:
            options["timeout"] = timeout
        if stop is not None:
            options["stop"] = stop
        measured = self._probe(result.get("url", ""), result.get("referer", ""), **options)
        ratio = getattr(measured, "ratio", None)
        if ratio is not None:
            result["cdn_bytes_per_second"] = float(
                getattr(measured, "bytes_per_second", 0.0) or 0.0
            )
            result["cdn_ratio"] = float(ratio)
        return measured

    def accept(self, extractor, result):
        if not self.enabled:
            self._final = result
            return True
        return self.consider(extractor, [(result, self.measure(result))])

    def consider(self, extractor, measured):
        """Choose among one source's measured streams, in server order.

        Smooth streams (ratio >= SUSTAINABLE_SPEED_RATIO): the highest bitrate wins, then
        the fastest. Otherwise the source's fastest slow stream is kept for later, and an
        unmeasured one is used only while no slow stream is waiting.
        """
        native = [item for item in measured if not _is_web_player_result(item[0])]
        pool = native or measured
        rated = [
            (getattr(m, "ratio", None), m, result)
            for result, m in pool
            if getattr(m, "ratio", None) is not None
        ]
        smooth = [item for item in rated if item[0] >= SUSTAINABLE_SPEED_RATIO]
        if smooth:
            self._final = max(
                smooth, key=lambda item: (item[1].required_bytes_per_second, item[0])
            )[2]
            return True
        if rated:
            ratio, _, result = max(rated, key=lambda item: item[0])
            label = SOURCE_LABELS.get(extractor.site_name, extractor.site_name)
            print(
                f"[animux] {label}: el CDN descarga a {ratio:.1f}x del bitrate; "
                "buscando una fuente más rápida con la misma calidad.",
                file=sys.stderr,
            )
            self._slow.append((ratio, result))
            return len(self._slow) > SPEED_FALLBACK_SOURCES
        if self._slow:
            return False
        self._final = pool[0][0]
        return True


class AnimeExtractor:
    """Search language-specific sources and resolve streams with fallback."""

    extractor_classes = EXTRACTOR_CLASSES

    def __init__(self, extractor_classes=None):
        classes = (
            self.extractor_classes
            if extractor_classes is None
            else extractor_classes
        )
        self._extractors = [extractor_class() for extractor_class in classes]
        self._source_match_cache = {}
        self._session_server_scores = {}
        self._preferred_servers = {}
        self.stream_probe = probe_stream_throughput

    @staticmethod
    def _normalized_title(value):
        value = unicodedata.normalize("NFKD", str(value or ""))
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
        value = value.lower()
        value = re.sub(
            r"\b(?:sub(?:titulado)?|dub(?:bed)?|doblaje|latino|"
            r"castellano|espanol)\b",
            " ",
            value,
        )
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    @classmethod
    def _title_facts(cls, value):
        normalized = cls._normalized_title(value)
        season = None
        match = re.search(
            r"\b(?:season|temporada|part)\s*([0-9]+)\b", normalized
        )
        if match:
            season = int(match.group(1))
        else:
            match = re.search(r"\b([0-9]+)(?:st|nd|rd|th) season\b", normalized)
            if match:
                season = int(match.group(1))
        media_type = "series"
        if re.search(r"\b(?:movie|film|pelicula)\b", normalized):
            media_type = "movie"
        elif re.search(r"\bova\b", normalized):
            media_type = "ova"
        year_match = re.search(r"\b(?:19|20)[0-9]{2}\b", normalized)
        return {
            "normalized": normalized,
            "season": season,
            "type": media_type,
            "year": int(year_match.group(0)) if year_match else None,
        }

    @classmethod
    def _match_score(cls, requested_title, result):
        requested = cls._title_facts(requested_title)
        titles = [result.get("title", "")]
        alternate_titles = result.get("alternate_titles") or []
        if isinstance(alternate_titles, str):
            alternate_titles = [alternate_titles]
        titles.extend(alternate_titles)
        scores = []
        for title in titles:
            candidate = cls._title_facts(title)
            for key in ("season", "year", "type"):
                if result.get(key) not in (None, ""):
                    candidate[key] = result[key]
            candidate["type"] = str(candidate["type"]).lower()
            if candidate["type"] in {"tv", "ona", "series"}:
                candidate["type"] = "series"
            incompatible = False
            for key in ("season", "year"):
                if (
                    requested[key] is not None
                    and candidate[key] is not None
                    and requested[key] != candidate[key]
                ):
                    incompatible = True
            if requested["type"] != candidate["type"] and (
                requested["type"] != "series"
                or candidate["type"] != "series"
            ):
                incompatible = True
            left = requested["normalized"]
            right = candidate["normalized"]
            if incompatible or not left or not right:
                scores.append(0.0)
                continue
            if left.replace(" ", "") == right.replace(" ", ""):
                # Same name, only spaced differently: AnimeAV1's "Remonster" is "Re:Monster".
                scores.append(1.0)
                continue
            left_tokens = set(left.split())
            right_tokens = set(right.split())
            if _adds_meaningful_words(left_tokens, right_tokens):
                # "Monster" inside "Re:Monster", "Overlord" inside "Overlord II": another work
                # or season, though nearly every letter matches (it scored 0.69-0.74).
                scores.append(0.0)
                continue
            sequence = difflib.SequenceMatcher(None, left, right).ratio()
            token_score = (
                len(left_tokens & right_tokens)
                / len(left_tokens | right_tokens)
                if left_tokens | right_tokens
                else 0.0
            )
            scores.append((sequence * 0.6) + (token_score * 0.4))
        return round(max(scores or [0.0]), 4)

    def _source_candidate(
        self, extractor, title_or_id, episode, title, dub, stop_event
    ):
        source, identifier = _split_source_id(title_or_id)
        requested_title = title or (
            self._fallback_title(identifier, source) if source else str(identifier)
        )
        if stop_event.is_set():
            raise TimeoutError("cancelled")

        if source == extractor.site_name:
            matches = [{
                "id": title_or_id,
                "title": title or self._fallback_title(identifier, source),
                "extractor": source,
            }]
        else:
            matches = extractor.search(requested_title, dub=dub)
        if stop_event.is_set():
            raise TimeoutError("cancelled")
        if not matches:
            return SourceCandidate(
                extractor.site_name,
                SOURCE_LABELS.get(extractor.site_name, extractor.site_name),
                "",
                "",
                str(episode),
                False,
                status="unavailable",
                failure_reason="no matching title",
            )

        ranked = sorted(
            (
                (self._match_score(requested_title, result), result)
                for result in matches
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        viable = []
        requested_episode = str(episode)
        for score, result in ranked:
            if score < 0.62 and source != extractor.site_name:
                continue
            episodes = extractor.list_episodes(result["id"], dub=dub)
            if requested_episode in {str(number) for number in episodes}:
                viable.append((score, result))
        if not viable:
            best_score, best = ranked[0]
            reason = (
                "title mismatch"
                if best_score < 0.62 and source != extractor.site_name
                else "episode unavailable"
            )
            return SourceCandidate(
                extractor.site_name,
                SOURCE_LABELS.get(extractor.site_name, extractor.site_name),
                "",
                str(best.get("title", "")),
                requested_episode,
                False,
                status="unavailable",
                failure_reason=reason,
                match_score=best_score,
            )
        best_score, best = viable[0]
        if (
            len(viable) > 1
            and abs(best_score - viable[1][0]) <= 0.04
            and self._normalized_title(best.get("title"))
            != self._normalized_title(viable[1][1].get("title"))
        ):
            return SourceCandidate(
                extractor.site_name,
                SOURCE_LABELS.get(extractor.site_name, extractor.site_name),
                "",
                str(best.get("title", "")),
                requested_episode,
                False,
                status="ambiguous",
                failure_reason="multiple close title matches",
                match_score=best_score,
            )

        servers = extractor.list_episode_servers(
            best["id"], requested_episode, dub=dub
        )
        if not servers:
            return SourceCandidate(
                extractor.site_name,
                SOURCE_LABELS.get(extractor.site_name, extractor.site_name),
                str(best["id"]),
                str(best.get("title", "")),
                requested_episode,
                False,
                status="unavailable",
                failure_reason="episode has no servers",
                match_score=best_score,
            )
        return SourceCandidate(
            extractor.site_name,
            SOURCE_LABELS.get(extractor.site_name, extractor.site_name),
            str(best["id"]),
            str(best.get("title", "")),
            requested_episode,
            True,
            server_count=len(servers),
            status="available",
            match_score=best_score,
        )

    def extract(self, url):
        for extractor in self._extractors:
            match = re.match(extractor._VALID_URL, url)
            if match:
                return extractor.extract(url, match)
        raise ValueError(f"Ningún extractor interno soporta la URL: {url}")

    def _ordered_extractors(self, lang="es", dub=False, preferred_source=None):
        if lang not in {"es", "en"}:
            raise ValueError(f"Idioma no soportado: {lang}")
        extractors_by_source = {
            extractor.site_name: extractor
            for extractor in self._extractors
        }
        source_order = list(SOURCE_ORDER[(lang, bool(dub))])
        if preferred_source in extractors_by_source:
            source_order.insert(0, preferred_source)
        seen = set()
        ordered = []
        for source in source_order:
            if (
                source in seen
                or source in RETIRED_SOURCES
                or source not in extractors_by_source
            ):
                continue
            seen.add(source)
            ordered.append(extractors_by_source[source])
        return [
            extractor
            for extractor in ordered
            if not dub or getattr(extractor, "supports_dub", False)
        ]

    @staticmethod
    def _fallback_title(identifier, source=None):
        value = urllib.parse.unquote(str(identifier or "").rstrip("/"))
        value = value.rsplit("/", 1)[-1]
        if source == "anidb":
            # AniDB slugs end in their catalogue id: "solo-leveling-4883".
            value = re.sub(r"-\d+$", "", value)
        return value.replace("-", " ").replace("_", " ")

    @staticmethod
    def _record_error(extractor, action, exc, errors=None):
        safe_error = re.sub(
            r"https?://\S+", "<redacted-url>", str(exc)
        )
        safe_error = re.sub(
            r"(?i)\b(?:token|signature|auth|key)=\S+",
            "<redacted-secret>",
            safe_error,
        )
        message = f"{extractor.site_name}: {safe_error}"
        if errors is not None:
            errors.append(message)
        log = getattr(extractor, "_log", None)
        if callable(log):
            log(
                f"[{extractor.site_name}][Aviso] "
                f"{action} falló: {safe_error}"
            )

    def list_episode_sources(
        self,
        title_or_id,
        episode,
        lang="es",
        dub=False,
        title=None,
        timeout_per_source=8.0,
        global_timeout=20.0,
    ):
        """Check the requested episode at every compatible source."""
        ordered = self._ordered_extractors(lang=lang, dub=dub)
        if not ordered:
            return []
        cache_key = (
            str(title_or_id),
            str(episode),
            str(lang),
            bool(dub),
            str(title or ""),
        )
        if cache_key in self._source_match_cache:
            return list(self._source_match_cache[cache_key])

        stop_event = threading.Event()
        results_by_source = {}
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=min(4, len(ordered)),
            thread_name_prefix="animux-source",
        )
        future_map = {
            executor.submit(
                self._source_candidate,
                extractor,
                title_or_id,
                episode,
                title,
                dub,
                stop_event,
            ): extractor
            for extractor in ordered
        }
        try:
            done, not_done = concurrent.futures.wait(
                future_map, timeout=max(0.1, float(global_timeout))
            )
            for future in done:
                extractor = future_map[future]
                try:
                    results_by_source[extractor.site_name] = future.result(
                        timeout=max(0.1, float(timeout_per_source))
                    )
                except Exception as exc:
                    results_by_source[extractor.site_name] = SourceCandidate(
                        extractor.site_name,
                        SOURCE_LABELS.get(
                            extractor.site_name, extractor.site_name
                        ),
                        "",
                        "",
                        str(episode),
                        False,
                        status="error",
                        failure_reason=str(exc),
                    )
            stop_event.set()
            for future in not_done:
                future.cancel()
                extractor = future_map[future]
                results_by_source[extractor.site_name] = SourceCandidate(
                    extractor.site_name,
                    SOURCE_LABELS.get(
                        extractor.site_name, extractor.site_name
                    ),
                    "",
                    "",
                    str(episode),
                    False,
                    status="error",
                    failure_reason="source timeout",
                )
        finally:
            stop_event.set()
            try:
                executor.shutdown(wait=True, cancel_futures=True)
            except TypeError:
                executor.shutdown(wait=True)

        results = [
            results_by_source[extractor.site_name] for extractor in ordered
        ]
        self._source_match_cache[cache_key] = tuple(results)
        return results

    def _best_episode_match(self, extractor, requested_title, episode, dub=False):
        """Return the best title match that actually contains the episode."""
        matches = extractor.search(requested_title, dub=dub)
        if not matches:
            return None
        ranked = sorted(
            ((self._match_score(requested_title, item), item) for item in matches),
            key=lambda pair: pair[0],
            reverse=True,
        )
        requested_episode = str(episode)
        for score, item in ranked:
            if score < 0.58:
                continue
            try:
                episodes = extractor.list_episodes(item["id"], dub=dub)
            except Exception:
                continue
            if requested_episode in {str(value) for value in episodes}:
                return score, item
        return None

    def resolve_episode_source(
        self,
        source_id,
        title_or_id,
        episode,
        server="auto",
        dub=False,
        title=None,
        lang="es",
        stream_profile="default",
        quality="best",
        preferred_server="",
    ):
        """Resolve exactly one selected site, with no cross-source fallback."""
        if source_id == "auto":
            return self.get_episode(
                title_or_id,
                episode,
                dub=dub,
                title=title,
                lang=lang,
                server=server,
                stream_profile=stream_profile,
                quality=quality,
                preferred_server=preferred_server,
            )
        extractor = next(
            (
                item
                for item in self._ordered_extractors(lang=lang, dub=dub)
                if item.site_name == source_id
            ),
            None,
        )
        if extractor is None:
            raise ValueError(
                f"Fuente no compatible con idioma/modo: {source_id}"
            )

        original_source, original_identifier = _split_source_id(title_or_id)
        if original_source == source_id:
            request_id = title_or_id
            matched_title = title or self._fallback_title(title_or_id)
        else:
            requested_title = title or self._fallback_title(
                original_identifier, original_source
            )
            try:
                selected_match = self._best_episode_match(
                    extractor, requested_title, episode, dub=dub
                )
            except Exception as exc:
                raise RuntimeError(f"{source_id}: {exc}") from exc
            if selected_match is None:
                raise RuntimeError(
                    f"{source_id}: episodio no disponible (unavailable): "
                    "no matching title/episode"
                )
            _, matched = selected_match
            request_id = str(matched["id"])
            matched_title = str(matched.get("title", requested_title))

        try:
            if server == "auto" and (
                stream_profile == "stable" or quality == "stable"
            ):
                result = self._resolve_stable_server(
                    extractor,
                    request_id,
                    episode,
                    dub=dub,
                    quality=quality,
                    preferred_server=preferred_server,
                )
            elif server == "auto":
                result = extractor.get_episode(request_id, episode, dub=dub)
            else:
                result = extractor.resolve_episode_server(
                    request_id, episode, server_id=server, dub=dub
                )
        except Exception as exc:
            raise RuntimeError(f"{source_id}: {exc}") from exc
        result.setdefault("source", source_id)
        result.setdefault("source_label", SOURCE_LABELS.get(source_id, source_id))
        result.setdefault("matched_title", matched_title)
        return result

    def _resolve_stable_server(
        self,
        extractor,
        request_id,
        episode,
        dub=False,
        quality="best",
        preferred_server="",
    ):
        candidates = extractor.list_episode_servers(
            request_id, episode, dub=dub
        )
        preferred = (
            preferred_server
            or self._preferred_servers.get(extractor.site_name)
        )
        if preferred:
            candidates = sorted(
                candidates,
                key=lambda item: item.candidate_id != preferred,
            )
        candidates = candidates[:3]
        resolved = []
        for candidate in candidates:
            try:
                result = extractor.resolve_episode_server(
                    request_id,
                    episode,
                    server_id=candidate.candidate_id,
                    dub=dub,
                )
            except Exception:
                self._session_server_scores[candidate.candidate_id] = {
                    "success": 0,
                    "failures": 1,
                }
                continue
            resolved.append(result)
        if not resolved:
            raise RuntimeError(
                f"{extractor.site_name}: ningún servidor se pudo resolver."
            )
        winner, measurements = choose_stable_stream(resolved)
        if winner is None:
            raise RuntimeError(
                f"{extractor.site_name}: ningún servidor estable disponible."
            )
        for measurement in measurements:
            self._session_server_scores[measurement.candidate_id] = {
                "success": 1 if measurement.ok else 0,
                "failures": 0 if measurement.ok else 1,
                "latency": measurement.latency,
                "bytes_per_second": measurement.bytes_per_second,
            }
        candidate_id = winner.get("candidate_id", "")
        if candidate_id:
            self._preferred_servers[extractor.site_name] = candidate_id
        if quality == "stable":
            measurement = next(
                (
                    item for item in measurements
                    if item.candidate_id == candidate_id and item.ok
                ),
                None,
            )
            if measurement:
                selected_quality = choose_stable_quality(
                    measurement.bytes_per_second,
                    ("1080p", "720p", "480p", "360p"),
                )
                if selected_quality:
                    winner["stable_quality"] = selected_quality
                    winner["quality_reason"] = (
                        "measured startup throughput with safety margin"
                    )
        return winner

    def search(self, title, dub=False, lang="es"):
        ordered = self._ordered_extractors(lang=lang, dub=dub)

        for extractor in ordered:
            try:
                results = extractor.search(title, dub=dub)
            except Exception as exc:
                self._record_error(extractor, "Búsqueda", exc)
                continue
            if results:
                return results
        return []

    def list_episodes(self, title_or_id, dub=False, lang="es"):
        source, identifier = _split_source_id(title_or_id)
        ordered = self._ordered_extractors(
            lang=lang, dub=dub, preferred_source=source
        )
        errors = []
        fallback_title = (
            self._fallback_title(identifier, source) if source else str(identifier)
        )

        if source and ordered and ordered[0].site_name == source:
            selected = ordered[0]
            try:
                episodes = selected.list_episodes(title_or_id, dub=dub)
                if episodes:
                    return episodes
            except Exception as exc:
                self._record_error(selected, "Listado de episodios", exc, errors)

        for extractor in ordered:
            if source and extractor.site_name == source:
                continue
            try:
                matches = extractor.search(fallback_title, dub=dub)
                if not matches:
                    raise RuntimeError("sin coincidencias")
                for result in matches:
                    episodes = extractor.list_episodes(result["id"], dub=dub)
                    if episodes:
                        return episodes
                raise RuntimeError("sin episodios")
            except Exception as exc:
                self._record_error(extractor, "Listado de episodios", exc, errors)

        if source and not any(item.site_name == source for item in ordered):
            errors.insert(0, f"{source}: no soporta este idioma o modo")

        raise RuntimeError(
            "No se pudo obtener la lista de episodios. " + "; ".join(errors)
        )

    def get_episode(
        self,
        title_or_id,
        episode,
        dub=False,
        title=None,
        lang="es",
        server="auto",
        source="auto",
        stream_profile="default",
        quality="best",
        preferred_server="",
    ):
        if source != "auto":
            return self.resolve_episode_source(
                source,
                title_or_id,
                episode,
                server=server,
                dub=dub,
                title=title,
                lang=lang,
                stream_profile=stream_profile,
                quality=quality,
                preferred_server=preferred_server,
            )
        if server != "auto":
            return self.resolve_episode_server(
                title_or_id,
                episode,
                server_id=server,
                dub=dub,
                title=title,
                lang=lang,
            )

        source, identifier = _split_source_id(title_or_id)
        ordered = self._ordered_extractors(
            lang=lang, dub=dub, preferred_source=source
        )
        errors = []
        speed = _SpeedSelection(
            self.stream_probe,
            enabled=os.environ.get("ANIMUX_SPEED_CHECK", "1") != "0",
        )
        search_started = time.monotonic()

        if source:
            selected = next(
                (item for item in ordered if item.site_name == source), None
            )
            if selected:
                try:
                    if (
                        stream_profile == "stable"
                        or quality == "stable"
                    ):
                        return self._resolve_stable_server(
                            selected,
                            title_or_id,
                            episode,
                            dub=dub,
                            quality=quality,
                            preferred_server=preferred_server,
                        )
                    if self._measured_episode(
                        selected, title_or_id, episode, dub, speed
                    ):
                        return speed.best()
                except Exception as exc:
                    self._record_error(selected, "Episodio", exc, errors)

        fallback_title = title or (
            self._fallback_title(identifier, source) if source else identifier
        )

        for extractor in ordered:
            if source and extractor.site_name == source:
                continue
            if (
                speed.best() is not None
                and time.monotonic() - search_started > EPISODE_SEARCH_SECONDS
            ):
                break  # a slow stream now beats a long search for a faster one
            try:
                selected_match = self._best_episode_match(
                    extractor, fallback_title, episode, dub=dub
                )
                if selected_match is None:
                    raise RuntimeError("sin coincidencia exacta con ese episodio")
                _, matched = selected_match
                if stream_profile == "stable" or quality == "stable":
                    return self._resolve_stable_server(
                        extractor,
                        matched["id"],
                        episode,
                        dub=dub,
                        quality=quality,
                        preferred_server=preferred_server,
                    )
                if self._measured_episode(
                    extractor, matched["id"], episode, dub, speed
                ):
                    return speed.best()
            except Exception as exc:
                self._record_error(extractor, "Episodio", exc, errors)

        if speed.best() is not None:
            return speed.best()
        raise RuntimeError(
            "Ninguna fuente devolvió el episodio. " + "; ".join(errors)
        )

    def _measured_episode(self, extractor, request_id, episode, dub, speed):
        """Resolve one source; True when `speed` has its final pick.

        With the speed check on and several servers listed, they race (see _race_servers);
        otherwise the source's own single answer is measured, as before.
        """
        candidates = []
        lister = getattr(extractor, "list_episode_servers", None)
        if speed.enabled and callable(lister):
            try:
                candidates = list(lister(request_id, episode, dub=dub))
            except NotImplementedError:
                candidates = []  # this site has no per-server listing: single answer
            except Exception as exc:
                self._record_error(extractor, "Servidores", exc)
                candidates = []
        if len(candidates) < 2:
            result = extractor.get_episode(request_id, episode, dub=dub)
            return speed.accept(extractor, result)
        measured = self._race_servers(
            extractor, request_id, episode, dub, candidates[:MAX_RACED_SERVERS], speed
        )
        if not measured:
            # Nothing answered within the race (a slow network): do not drop a source that
            # plays the old way, which has no overall deadline, only per-request timeouts.
            result = extractor.get_episode(request_id, episode, dub=dub)
            return speed.accept(extractor, result)
        return speed.consider(extractor, measured)

    def _race_servers(self, extractor, request_id, episode, dub, candidates, speed):
        """Resolve and measure every candidate at once, within SERVER_RACE_SECONDS.

        Each link must arrive within SERVER_RACE_SECONDS; each one that does is measured for
        SERVER_PROBE_SECONDS. Daemon threads: a server that hangs past the deadline is left behind (each request
        has its own timeout) and never holds the episode or the program's exit.
        Returns [(result, measurement)] in server order.
        """
        resolve_deadline = time.monotonic() + SERVER_RACE_SECONDS
        deadline = resolve_deadline + SERVER_PROBE_SECONDS
        finished = queue.Queue()
        race_over = threading.Event()  # stops the measurements nobody will read

        def run(index, candidate):
            try:
                result = extractor.resolve_episode_server(
                    request_id, episode, server_id=candidate.candidate_id, dub=dub
                )
                if time.monotonic() > resolve_deadline:
                    raise RuntimeError("el servidor respondió después del tiempo límite")
                finished.put((index, result, speed.measure(
                    result, timeout=SERVER_PROBE_SECONDS, stop=race_over
                )))
            except Exception as exc:
                finished.put((index, exc, None))

        for index, candidate in enumerate(candidates):
            threading.Thread(
                target=run, args=(index, candidate), daemon=True,
                name="animux-server-race",
            ).start()
        measured = []
        for _ in candidates:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                index, result, measurement = finished.get(timeout=remaining)
            except queue.Empty:
                break
            if isinstance(result, Exception):
                self._record_error(extractor, "Servidor", result)
                continue
            measured.append((index, result, measurement))
            ratio = getattr(measurement, "ratio", None)
            if ratio is not None and ratio >= SUSTAINABLE_SPEED_RATIO:
                deadline = min(deadline, time.monotonic() + SMOOTH_GRACE_SECONDS)
        race_over.set()
        measured.sort(key=lambda item: item[0])
        return [(result, measurement) for _, result, measurement in measured]

    def _episode_requests(
        self, title_or_id, dub=False, title=None, lang="es"
    ):
        """Yield source-specific identifiers in the existing fallback order."""
        source, identifier = _split_source_id(title_or_id)
        ordered = self._ordered_extractors(
            lang=lang, dub=dub, preferred_source=source
        )
        fallback_title = title or (
            self._fallback_title(identifier, source) if source else identifier
        )
        for extractor in ordered:
            if source and extractor.site_name == source:
                yield extractor, title_or_id
                continue
            try:
                matches = extractor.search(fallback_title, dub=dub)
            except Exception as exc:
                self._record_error(extractor, "Búsqueda", exc)
                continue
            if not matches:
                continue
            yield extractor, matches[0]["id"]

    def list_episode_servers(
        self,
        title_or_id,
        episode,
        dub=False,
        title=None,
        lang="es",
    ):
        errors = []
        requested_source, _ = _split_source_id(title_or_id)
        try:
            requests = self._episode_requests(
                title_or_id, dub=dub, title=title, lang=lang
            )
            for extractor, request_id in requests:
                try:
                    candidates = extractor.list_episode_servers(
                        request_id, episode, dub=dub
                    )
                except Exception as exc:
                    self._record_error(
                        extractor, "Servidores", exc, errors
                    )
                    if requested_source:
                        break
                    continue
                if candidates:
                    return candidates
                if requested_source:
                    break
        except Exception as exc:
            errors.append(str(exc))
        raise RuntimeError(
            "No se pudieron enumerar servidores. " + "; ".join(errors)
        )

    def resolve_episode_server(
        self,
        title_or_id,
        episode,
        server_id,
        dub=False,
        title=None,
        lang="es",
    ):
        if server_id == "auto":
            return self.get_episode(
                title_or_id,
                episode,
                dub=dub,
                title=title,
                lang=lang,
            )
        requested_source = None
        if ":" in str(server_id):
            possible_source = str(server_id).split(":", 1)[0]
            if possible_source in SUPPORTED_SOURCES:
                requested_source = possible_source
        title_source, _ = _split_source_id(title_or_id)
        if requested_source is None and title_source:
            requested_source = title_source
        available = []
        errors = []
        matches = []
        try:
            requests = self._episode_requests(
                title_or_id, dub=dub, title=title, lang=lang
            )
            for extractor, request_id in requests:
                if (
                    requested_source
                    and extractor.site_name != requested_source
                ):
                    continue
                try:
                    candidates = extractor.list_episode_servers(
                        request_id, episode, dub=dub
                    )
                except Exception as exc:
                    self._record_error(
                        extractor, "Servidores", exc, errors
                    )
                    continue
                available.extend(
                    candidate.candidate_id for candidate in candidates
                )
                for candidate in candidates:
                    if extractor._candidate_matches(candidate, server_id):
                        matches.append((extractor, request_id, candidate))
        except RuntimeError as exc:
            errors.append(str(exc))

        if len(matches) > 1 and ":" not in str(server_id):
            choices = ", ".join(
                candidate.candidate_id for _, _, candidate in matches
            )
            raise ValueError(
                f"Servidor ambiguo: {server_id}. "
                f"Usa uno de estos IDs cualificados: {choices}."
            )
        if matches:
            extractor, request_id, candidate = matches[0]
            try:
                return extractor.resolve_episode_server(
                    request_id,
                    episode,
                    server_id=candidate.candidate_id,
                    dub=dub,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"{extractor.site_name}: el servidor seleccionado "
                    f"falló: {exc}"
                ) from exc
        available_text = ", ".join(available) or "ninguno"
        detail = f" Disponibles: {available_text}."
        if errors:
            detail += " " + "; ".join(errors)
        raise ValueError(
            f"Servidor no disponible para este episodio: {server_id}."
            + detail
        )


__all__ = [
    "AnimeExtractor",
    "SourceCandidate",
    "JkanimeExtractor",
    "AnimeFLVExtractor",
    "AnimeAV1Extractor",
    "AnimeFenixExtractor",
    "TioAnimeExtractor",
    "MonoschinoExtractor",
    "AniDBExtractor",
    "AniZoneExtractor",
    "MiruroExtractor",
    "GogoanimeExtractor",
    "EXTRACTOR_CLASSES",
    "SOURCE_ORDER",
]


