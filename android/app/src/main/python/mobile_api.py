"""Facade between the Android app (Kotlin, via Chaquopy) and the extractors.

Every function returns a JSON string and never raises: errors come back as
``{"ok": false, "error": "<message>"}`` so nothing crosses the Java
boundary as an exception. No Android imports: this also runs on desktop.
"""

import argparse
import hashlib
import html
import json
import os
import re
import tempfile
import threading
import time
import urllib.request
from datetime import date
from pathlib import Path

from extractors import AnimeExtractor
from extractors.hls_proxy import HlsPrefetchProxy
from extractors import home_feed as _home
from extractors.safety import (
    is_safe_http_url,
    is_safe_origin,
    read_limited,
    urlopen as safe_urlopen,
)

try:
    import animux_library
except ImportError:  # desktop checkout: the helper has no .py extension
    import importlib.machinery
    import importlib.util
    import sys

    _loader = importlib.machinery.SourceFileLoader(
        "animux_library", str(Path(__file__).resolve().parents[5] / "animux-library")
    )
    animux_library = importlib.util.module_from_spec(importlib.util.spec_from_loader("animux_library", _loader))
    sys.modules["animux_library"] = animux_library
    _loader.exec_module(animux_library)

_extractor = None  # created lazily so a failing import/init is reported as JSON
_files_dir = ""
_cache_dir = ""
_library_lock = threading.Lock()
_proxy = None
_proxy_lock = threading.Lock()

_RESULT_KEYS = (
    "url", "referer", "origin", "extractor", "audio_lang",
    "subtitle_url", "subtitle_lang", "ext",
)
_SUBTITLE_MAX_BYTES = 5 * 1024 * 1024
_ANILIST_URL = "https://graphql.anilist.co"
_ANILIST_QUERY = (
    "query ($search: String) { Media(search: $search, type: ANIME) "
    "{ coverImage { large } description episodes } }"
)
_WATCHED_FRACTION = 0.9
_ITEM_KEYS = ("id", "title", "total_episodes", "extractor")
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
# Sources label subtitles loosely (Miruro serves ASS as "vtt" with a .jpeg
# name), so the real format is read from the content.
_SUBTITLE_FORMATS = (
    ("text/vtt", ".vtt", re.compile(rb"\AWEBVTT")),
    ("text/x-ssa", ".ass", re.compile(rb"\A\[Script Info\]", re.IGNORECASE)),
    ("application/x-subrip", ".srt", re.compile(rb"\A\d+\r?\n\d{1,2}:\d{2}:\d{2}[,.]\d{3} -->")),
)


def _ok(**payload):
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _error(exc):
    return json.dumps({"ok": False, "error": str(exc) or type(exc).__name__}, ensure_ascii=False)


def _make_extractor():
    return AnimeExtractor()


def _get_extractor():
    global _extractor
    if _extractor is None:
        _extractor = _make_extractor()
    return _extractor


def _text(value):
    return "" if value is None else str(value)


def configure(files_dir, cache_dir):
    global _files_dir, _cache_dir
    _files_dir = _text(files_dir)
    _cache_dir = _text(cache_dir)
    return _ok()


def search(query, lang, dub):
    try:
        items = _get_extractor().search(_text(query), dub=bool(dub), lang=_text(lang)) or []
        return _ok(items=[{key: item.get(key, "") for key in _ITEM_KEYS} for item in items])
    except Exception as exc:
        return _error(exc)


def episodes(item_id, lang, dub, title):
    try:
        numbers = _get_extractor().list_episodes(
            _text(item_id) or _text(title), dub=bool(dub), lang=_text(lang)
        ) or []
        return _ok(episodes=[str(number) for number in numbers])
    except Exception as exc:
        return _error(exc)


def _float(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def episode(item_id, number, lang, dub, title, source="auto", server="auto"):
    try:
        source = _text(source) or "auto"
        server = _text(server) or "auto"
        options = {}
        if source != "auto":
            options["source"] = source
        if server != "auto":
            options["server"] = server
        result = _get_extractor().get_episode(
            _text(item_id) or _text(title), _text(number), dub=bool(dub),
            title=_text(title) or None, lang=_text(lang), **options,
        )
        reply = {key: _text(result.get(key)) for key in _RESULT_KEYS}
        # Provider data is untrusted (SEC-07): the player only gets http(s).
        # Android's network security config does not cover Python sockets.
        if not is_safe_http_url(reply["url"]):
            raise ValueError("el proveedor devolvió una URL de stream inválida")
        for key in ("referer", "subtitle_url"):
            if not is_safe_http_url(reply[key]):
                reply[key] = ""
        if not is_safe_origin(reply["origin"]):
            reply["origin"] = ""
        reply["source"] = _text(result.get("source") or result.get("extractor"))
        reply["server_label"] = _text(result.get("server_label"))
        reply["cdn_bytes_per_second"] = _float(result.get("cdn_bytes_per_second"))
        reply["cdn_ratio"] = _float(result.get("cdn_ratio"))
        return _ok(result=reply)
    except Exception as exc:
        return _error(exc)


def sources(item_id, number, lang, dub, title):
    try:
        candidates = _get_extractor().list_episode_sources(
            _text(item_id) or _text(title), _text(number), lang=_text(lang),
            dub=bool(dub), title=_text(title) or None,
        ) or []
        return _ok(sources=[
            {"source_id": c.source_id, "label": c.source_label,
             "status": c.status, "detail": c.failure_reason or ""}
            for c in candidates
        ])
    except Exception as exc:
        return _error(exc)


def servers(item_id, number, lang, dub, title, source="auto"):
    try:
        extractor = _get_extractor()
        identifier = _text(item_id) or _text(title)
        source = _text(source) or "auto"
        if source != "auto":
            # Same flow as `extractor.py servers --source`.
            found = extractor.list_episode_sources(
                identifier, _text(number), lang=_text(lang), dub=bool(dub),
                title=_text(title) or None,
            )
            selected = next(
                (c for c in found if c.source_id == source and c.available), None
            )
            if selected is None:
                raise RuntimeError(f"{source}: episodio no disponible.")
            identifier = selected.anime_id
        candidates = extractor.list_episode_servers(
            identifier, _text(number), dub=bool(dub),
            title=_text(title) or None, lang=_text(lang),
        ) or []
        return _ok(servers=[
            {"candidate_id": c.candidate_id, "label": c.server_label,
             "quality": c.quality, "status": c.status}
            for c in candidates
        ])
    except Exception as exc:
        return _error(exc)


def _post_json(url, payload, timeout=15):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": _USER_AGENT},
    )
    with safe_urlopen(request, timeout=timeout) as response:
        return json.loads(read_limited(response, 2 * 1024 * 1024).decode("utf-8"))


def details(title):
    try:
        payload = _post_json(_ANILIST_URL, {
            "query": _ANILIST_QUERY, "variables": {"search": _text(title)},
        })
        media = ((payload or {}).get("data") or {}).get("Media") or {}
        synopsis = html.unescape(re.sub(r"<[^>]*>", " ", _text(media.get("description"))))
        synopsis = re.sub(r"[ \t]+", " ", synopsis).strip()[:600]
        total = media.get("episodes")
        return _ok(
            cover_url=_text((media.get("coverImage") or {}).get("large")),
            synopsis=synopsis,
            total_episodes=total if isinstance(total, int) else 0,
        )
    except Exception as exc:
        return _error(exc)



# Home screen lists (see extractors/home_feed.py). Fresh for 30 min; offline, a list
# up to a day old is better than an empty screen.
_HOME_FRESH_S = 1800
_HOME_STALE_S = 86400
_HOME_SECTIONS = ("latest", "airing", "trending", "upcoming")
# The bridge answers one call at a time: a slow network must not hold "seguir viendo" for long.
_HOME_BUDGET_S = 20
_HOME_ANILIST_TIMEOUT_S = 10
_HOME_PAGE_MIN_S = 5
# JKAnime first: its episodes stream as HLS that the proxy fetches in parallel (8.9 Mbps
# measured), while AnimeAV1's usually resolve to mp4upload, one slow connection (~2 Mbps).
_HOME_LATEST_PAGES = (
    ("https://jkanime.net/", _home.parse_jkanime_latest),
    ("https://animeav1.com/", _home.parse_animeav1_latest),
)


def _get_text(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with safe_urlopen(request, timeout=timeout) as response:
        return read_limited(response, 3 * 1024 * 1024).decode("utf-8", "replace")


def _home_cache_path(lang, dub):
    # Bump the version when the feed's sources or shape change, so an old cache is not served.
    return Path(_cache_dir) / f"home_feed_v2_{lang}_{'dub' if dub else 'sub'}.json"


def _fetch_home(lang, dub):
    """Each part fails alone; raises only when nothing at all could be fetched."""
    feed = {name: [] for name in _HOME_SECTIONS}
    reached = False
    start = time.monotonic()
    try:
        payload = _post_json(_ANILIST_URL, {
            "query": _home.ANILIST_HOME_QUERY,
            "variables": _home.anilist_variables(date.today()),
        }, timeout=_HOME_ANILIST_TIMEOUT_S)
        feed.update(_home.parse_anilist_home(payload, time.time()))
        reached = True
    except Exception as exc:
        print(f"[home] AniList: {type(exc).__name__}")
    if lang == "es" and not dub:
        for index, (url, parse) in enumerate(_HOME_LATEST_PAGES):
            remaining = _HOME_BUDGET_S - (time.monotonic() - start)
            if index > 0 and remaining < _HOME_PAGE_MIN_S:
                break  # the fallback page only runs while the budget lasts
            try:
                feed["latest"] = parse(_get_text(url, timeout=max(_HOME_PAGE_MIN_S, min(15, remaining))))
                reached = True
            except Exception as exc:
                print(f"[home] latest page: {type(exc).__name__}")
            if feed["latest"]:
                break
    if not reached:
        raise OSError("home feed unavailable")
    return feed


def _read_home_cache(path, max_age):
    try:
        if time.time() - path.stat().st_mtime > max_age:
            return None
        cached = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(cached, dict) or not all(isinstance(cached.get(n), list) for n in _HOME_SECTIONS):
        return None
    return {name: cached[name] for name in _HOME_SECTIONS}


def home_feed(lang, dub, allow_stale=False):
    """Inicio's lists. allow_stale answers from a cache up to a day old without the network
    (stale=True when it is past 30 min), so the app can show it at once and ask again."""
    try:
        lang, dub = _text(lang), bool(dub)
        if lang not in ("es", "en"):
            raise ValueError("idioma no soportado")
        path = _home_cache_path(lang, dub)
        cached = _read_home_cache(path, _HOME_FRESH_S)
        if cached is not None:
            return _ok(stale=False, **cached)
        if allow_stale is True:
            old = _read_home_cache(path, _HOME_STALE_S)
            if old is not None:
                return _ok(stale=True, **old)
        try:
            feed = _fetch_home(lang, dub)
        except OSError:
            stale = _read_home_cache(path, _HOME_STALE_S) or {name: [] for name in _HOME_SECTIONS}
            return _ok(stale=True, **stale)
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            print(f"[home] cache write: {type(exc).__name__}")
        return _ok(stale=False, **feed)
    except Exception as exc:
        return _error(exc)

def _library_path():
    return Path(_files_dir) / "library.json"


def _history_path():
    return Path(_files_dir) / "history.json"


def _entry_args(item_id, title="", lang="", mode="", total=None, episode=""):
    return argparse.Namespace(
        id=_text(item_id), title=_text(title), language=_text(lang), mode=_text(mode),
        total=total, episode=_text(episode), status=None, provider="",
    )


def _require(data, item_id):
    return animux_library.require_entry(data, _text(item_id))


def library(view):
    try:
        with _library_lock:
            data = animux_library.load_library(_library_path())
        return _ok(entries=animux_library.sorted_entries(data, _text(view) or "all"))
    except Exception as exc:
        return _error(exc)


def library_upsert(item_id, title, lang, mode, total):
    try:
        with _library_lock:
            path = _library_path()
            data = animux_library.load_library(path)
            args = _entry_args(item_id, title, lang, mode, total)
            timestamp = animux_library.now()
            entry = data.get(args.id)
            if entry is None:
                entry = data[args.id] = animux_library.new_entry(args, timestamp)
            else:
                animux_library.update_metadata(entry, args)
                entry["updated_at"] = timestamp
            animux_library.atomic_write(path, data)
        return _ok(entry=entry)
    except Exception as exc:
        return _error(exc)


def library_status(item_id, status):
    try:
        status = _text(status)
        if status not in animux_library.STATUSES:
            raise ValueError(f"invalid status: {status}")
        with _library_lock:
            path = _library_path()
            data = animux_library.load_library(path)
            entry = _require(data, item_id)
            animux_library.set_status(entry, status, animux_library.now())
            animux_library.atomic_write(path, data)
        return _ok(entry=entry)
    except Exception as exc:
        return _error(exc)


def library_favorite(item_id, favorite):
    try:
        with _library_lock:
            path = _library_path()
            data = animux_library.load_library(path)
            entry = _require(data, item_id)
            entry["favorite"] = bool(favorite)
            entry["updated_at"] = animux_library.now()
            animux_library.atomic_write(path, data)
        return _ok(entry=entry)
    except Exception as exc:
        return _error(exc)


def library_remove(item_id):
    try:
        with _library_lock:
            path = _library_path()
            data = animux_library.load_library(path)
            if data.pop(_text(item_id), None) is not None:
                animux_library.atomic_write(path, data)
        return _ok()
    except Exception as exc:
        return _error(exc)


def progress(item_id, title, lang, mode, episode, position_s, duration_s, total):
    try:
        position = _float(position_s)
        duration = _float(duration_s)
        args = _entry_args(item_id, title, lang, mode, total, episode)
        key = animux_library.clean_text(episode)
        if not key:
            raise ValueError("episode is required")
        watched = duration > 0 and position >= _WATCHED_FRACTION * duration
        with _library_lock:
            path = _library_path()
            data = animux_library.load_library(path)
            timestamp = animux_library.now()
            entry = data.get(args.id)
            if entry is None:
                entry = data[args.id] = animux_library.new_entry(args, timestamp)
            animux_library.update_metadata(entry, args)
            entry["resume"] = {
                "episode": key, "position_s": position,
                "duration_s": duration, "updated_at": timestamp,
            }
            marks = entry.get("progress")
            if not isinstance(marks, dict):
                marks = entry["progress"] = {}
            marks[key] = position
            if watched:
                animux_library.apply_watch(entry, key, timestamp)
                marks.pop(key, None)
            else:
                entry["updated_at"] = timestamp
            animux_library.atomic_write(path, data)
            history = animux_library.load_library(_history_path())
            history[args.id] = {
                "id": args.id, "title": entry.get("title", ""), "episode": key,
                "mode": entry.get("mode", ""), "language": entry.get("language", ""),
                "updated_at": timestamp,
            }
            animux_library.atomic_write(_history_path(), history)
        return _ok(entry=entry, watched=watched)
    except Exception as exc:
        return _error(exc)


def history(limit):
    try:
        with _library_lock:
            data = animux_library.load_library(_history_path())
        items = sorted(data.values(), key=lambda item: item.get("updated_at") or "", reverse=True)
        count = int(_float(limit))
        return _ok(items=items[:count] if count > 0 else items)
    except Exception as exc:
        return _error(exc)


_BACKUP_FORMAT = "animux-backup"
_BACKUP_VERSION = 1
_BACKUP_MAX_BYTES = 5 * 1024 * 1024


def backup_export():
    try:
        with _library_lock:
            payload = {
                "format": _BACKUP_FORMAT,
                "version": _BACKUP_VERSION,
                "library": animux_library.load_library(_library_path()),
                "history": animux_library.load_library(_history_path()),
            }
        return _ok(text=json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    except Exception as exc:
        return _error(exc)


def _backup_section(payload, name):
    section = payload.get(name)
    if not isinstance(section, dict):
        raise ValueError(f"respaldo inválido: '{name}' debe ser un objeto")
    for key, entry in section.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            raise ValueError(f"respaldo inválido: entrada de '{name}' no es un objeto")
    return section


def backup_import(text):
    """Replace library.json and history.json with a backup, only after the whole backup validates."""
    try:
        raw = _text(text)
        if len(raw.encode("utf-8")) > _BACKUP_MAX_BYTES:
            raise ValueError("respaldo demasiado grande")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("respaldo inválido: no es JSON") from exc
        if not isinstance(payload, dict) or payload.get("format") != _BACKUP_FORMAT:
            raise ValueError("respaldo inválido: no es un respaldo de animux")
        if payload.get("version") != _BACKUP_VERSION:
            raise ValueError("respaldo de una versión no soportada")
        library_data = _backup_section(payload, "library")
        history_data = _backup_section(payload, "history")
        with _library_lock:
            previous = animux_library.load_library(_library_path())
            animux_library.atomic_write(_library_path(), library_data)
            try:
                animux_library.atomic_write(_history_path(), history_data)
            except Exception:
                animux_library.atomic_write(_library_path(), previous)
                raise
        return _ok(library=len(library_data), history=len(history_data))
    except Exception as exc:
        return _error(exc)


def _stop_locked():
    global _proxy
    if _proxy is not None:
        try:
            _proxy.stop()
        finally:
            _proxy = None


def proxy_start(url, referer, origin):
    global _proxy
    with _proxy_lock:
        try:
            if not is_safe_http_url(_text(url)):
                raise ValueError("URL de stream inválida")
            _stop_locked()
            proxy = HlsPrefetchProxy(
                str(url), str(referer or ""), origin=str(origin or ""),
                workers=6, ahead=8, idle_timeout=900.0,
            )
            local_url = proxy.start()
            _proxy = proxy
            return _ok(url=local_url)
        except Exception as exc:
            return _error(exc)


def proxy_stop():
    with _proxy_lock:
        try:
            _stop_locked()
            return _ok()
        except Exception as exc:
            return _error(exc)


def _fetch_bytes(url, headers):
    if not is_safe_http_url(url, https_only=True):
        raise ValueError("URL de subtítulo inválida: solo https")
    request = urllib.request.Request(url, headers=headers)
    with safe_urlopen(request, timeout=15) as response:
        body = response.read(_SUBTITLE_MAX_BYTES + 1)
    if len(body) > _SUBTITLE_MAX_BYTES:
        raise ValueError("subtítulo demasiado grande")
    return body


def subtitle(url, referer, origin, cache_dir=None):
    """Download a subtitle with the stream's headers; detect its real format."""
    try:
        url = _text(url)
        headers = {"User-Agent": _USER_AGENT, "Accept": "*/*"}
        if referer:
            headers["Referer"] = _text(referer)
        if origin:
            headers["Origin"] = _text(origin)
        body = _fetch_bytes(url, headers)
        if len(body) > _SUBTITLE_MAX_BYTES:
            raise ValueError("subtítulo demasiado grande")
        head = body.lstrip(b"\xef\xbb\xbf \t\r\n")
        for mime, ext, pattern in _SUBTITLE_FORMATS:
            if pattern.match(head):
                directory = _text(cache_dir) or _cache_dir
                name = "sub-" + hashlib.sha1(url.encode("utf-8"), usedforsecurity=False).hexdigest()[:12] + ext
                path = os.path.join(directory, name)
                fd, temp = tempfile.mkstemp(prefix=".sub.", suffix=".tmp", dir=directory)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(body)
                    os.replace(temp, path)
                except BaseException:
                    if os.path.exists(temp):
                        os.unlink(temp)
                    raise
                return _ok(path=path, mime=mime)
        return _error(ValueError("formato de subtítulo desconocido"))
    except Exception as exc:
        return _error(exc)
