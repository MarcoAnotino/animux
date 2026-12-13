"""Facade between the Android app (Kotlin, via Chaquopy) and the extractors.

Every function returns a JSON string and never raises: errors come back as
``{"ok": false, "error": "<message>"}`` so nothing crosses the Java
boundary as an exception. No Android imports: this also runs on desktop.
"""

import json
import threading

from extractors import AnimeExtractor
from extractors.hls_proxy import HlsPrefetchProxy

_extractor = AnimeExtractor()
_proxy = None
_proxy_lock = threading.Lock()

_RESULT_KEYS = (
    "url", "referer", "origin", "extractor", "audio_lang",
    "subtitle_url", "subtitle_lang", "ext",
)
_ITEM_KEYS = ("id", "title", "total_episodes", "extractor")


def _ok(**payload):
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _error(exc):
    return json.dumps({"ok": False, "error": str(exc) or type(exc).__name__}, ensure_ascii=False)


def search(query, lang, dub):
    try:
        items = _extractor.search(str(query), dub=bool(dub), lang=str(lang)) or []
        return _ok(items=[{key: item.get(key, "") for key in _ITEM_KEYS} for item in items])
    except Exception as exc:
        return _error(exc)


def episodes(item_id, lang, dub, title):
    try:
        numbers = _extractor.list_episodes(str(item_id or title), dub=bool(dub), lang=str(lang)) or []
        return _ok(episodes=[str(number) for number in numbers])
    except Exception as exc:
        return _error(exc)


def episode(item_id, number, lang, dub, title):
    try:
        result = _extractor.get_episode(
            str(item_id or title), str(number), dub=bool(dub),
            title=str(title) or None, lang=str(lang),
        )
        return _ok(result={key: str(result.get(key) or "") for key in _RESULT_KEYS})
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
