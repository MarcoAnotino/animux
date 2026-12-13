"""Parse Miruro (miruro.cx) SvelteKit pages without a browser.

Miruro embeds its page data as JavaScript object literals (not JSON):
bare keys, ``\\u002F`` escapes, numbers like ``12.5`` and references to
hoisted variables (``subtitles:c`` with ``c[0]={...}`` earlier on the
line). This module reads those literals with a small recursive-descent
parser. Everything here is pure: no network, no subprocess.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass

__all__ = [
    "MiruroServer",
    "is_cloudflare_challenge",
    "normalize_origin",
    "parse_episode_numbers",
    "parse_search_items",
    "parse_tracks",
]

_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_KEYWORDS = {"true": True, "false": False, "null": None, "undefined": None}
_ENGLISH = {"en", "eng", "english"}
# Origin reaches player command lines: only plain host[:port] values pass.
_ORIGIN_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::\d{1,5})?\Z")


@dataclass(frozen=True)
class MiruroServer:
    name: str
    referer: str
    origin: str
    hls_url: str
    subtitle_url: str


class _Ref(dict):
    """A bare identifier inside a literal: a hoisted variable."""

    @property
    def name(self):
        return self["$ref"]


def normalize_origin(value: str) -> str:
    """Return ``scheme://host`` for an Origin header value, or ``""``."""
    value = (value or "").strip()
    if any(ch.isspace() for ch in value):
        return ""
    parts = urllib.parse.urlsplit(value)
    if parts.scheme in ("http", "https") and _ORIGIN_HOST.match(parts.netloc):
        return f"{parts.scheme}://{parts.netloc}"
    return ""


def is_cloudflare_challenge(page: str) -> bool:
    return bool(re.search(r"<title>\s*just a moment", page or "", re.IGNORECASE))


# --------------------------------------------------------------------------
# JavaScript literal reader


def _skip_ws(text, i):
    n = len(text)
    while i < n and text[i] in " \t\r\n":
        i += 1
    return i


def _read_string(text, i):
    quote = text[i]
    j = i + 1
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == quote:
            break
        j += 1
    if j >= n:
        raise ValueError("unterminated string")
    body = text[i + 1:j]
    if quote == "'":
        body = body.replace('\\\'', "'").replace('"', '\\"')
    # \xNN and stray escapes are valid JS but not JSON.
    body = re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", body)
    body = re.sub(r'\\([^"\\/bfnrtu])', r"\1", body)
    return json.loads('"' + body + '"'), j + 1


def _skip_balanced(text, i):
    """Skip a (...) group starting at text[i] == '('; strings respected."""
    depth = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "\"'":
            _, i = _read_string(text, i)
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced group")


def _js_literal(text, i):
    """Read one JS value starting at text[i]; return (value, end)."""
    i = _skip_ws(text, i)
    if i >= len(text):
        raise ValueError("unexpected end")
    ch = text[i]
    if ch == "{":
        result = {}
        i = _skip_ws(text, i + 1)
        while text[i] != "}":
            if text[i] in "\"'":
                key, i = _read_string(text, i)
            else:
                match = _IDENT.match(text, i) or _NUMBER.match(text, i)
                if not match:
                    raise ValueError(f"bad key at {i}")
                key, i = match.group(0), match.end()
            i = _skip_ws(text, i)
            if text[i] != ":":
                raise ValueError(f"expected ':' at {i}")
            result[key], i = _js_literal(text, i + 1)
            i = _skip_ws(text, i)
            if text[i] == ",":
                i = _skip_ws(text, i + 1)
            elif text[i] != "}":
                raise ValueError(f"expected ',' or '}}' at {i}")
        return result, i + 1
    if ch == "[":
        result = []
        i = _skip_ws(text, i + 1)
        while text[i] != "]":
            value, i = _js_literal(text, i)
            result.append(value)
            i = _skip_ws(text, i)
            if text[i] == ",":
                i = _skip_ws(text, i + 1)
            elif text[i] != "]":
                raise ValueError(f"expected ',' or ']' at {i}")
        return result, i + 1
    if ch in "\"'":
        return _read_string(text, i)
    if ch == "!" and text[i + 1:i + 2] in ("0", "1"):
        return text[i + 1] == "0", i + 2
    match = _NUMBER.match(text, i)
    if match:
        return match.group(0), match.end()
    match = _IDENT.match(text, i)
    if not match:
        raise ValueError(f"unexpected {ch!r} at {i}")
    word, i = match.group(0), match.end()
    if word in _KEYWORDS:
        return _KEYWORDS[word], i
    if word == "void":
        _, i = _js_literal(text, i)
        return None, i
    if word == "new":
        _, i = _js_literal(text, i)
        return None, i
    # Member access / call chains (a.b, f(x)) are opaque.
    opaque = False
    while i < len(text):
        if text[i] == "(":
            i = _skip_balanced(text, i)
            opaque = True
        elif text[i] == "." and _IDENT.match(text, i + 1):
            i = _IDENT.match(text, i + 1).end()
            opaque = True
        else:
            break
    if opaque:
        return None, i
    return _Ref({"$ref": word}), i


def _literals_after(page, marker):
    """Yield every literal that starts at the last char of ``marker``."""
    start = 0
    while True:
        pos = page.find(marker, start)
        if pos < 0:
            return
        start = pos + len(marker)
        try:
            value, _ = _js_literal(page, start - 1)
        except (ValueError, IndexError):
            continue
        yield pos, value


def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _first(values):
    if isinstance(values, list) and values:
        return "" if values[0] is None else str(values[0])
    return ""


# --------------------------------------------------------------------------
# Search


def parse_search_items(page: str) -> list[dict]:
    for _, items in _literals_after(page or "", "items:["):
        if not isinstance(items, list):
            continue
        results = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            titles = item.get("title") if isinstance(item.get("title"), dict) else {}
            title = titles.get("english") or titles.get("romaji") or titles.get("native")
            if not isinstance(title, str) or not title:
                continue
            ids = item.get("external_ids") if isinstance(item.get("external_ids"), dict) else {}
            counts = item.get("episode_counts") if isinstance(item.get("episode_counts"), dict) else {}
            results.append({
                "id": "miruro:" + item["id"],
                "title": title,
                "total_episodes": _to_int(item.get("episode_count")),
                "sub_episodes": _to_int(counts.get("sub")),
                "dub_episodes": _to_int(counts.get("dub")),
                "anilist_id": _first(ids.get("anilist")),
                "mal_id": _first(ids.get("mal")),
                "extractor": "miruro",
                # Other sources save romaji/native titles; keep them matchable.
                "alternate_titles": [
                    value for value in (titles.get("romaji"), titles.get("native"))
                    if isinstance(value, str) and value and value != title
                ],
            })
        if results:
            return results
    return []


# --------------------------------------------------------------------------
# Episodes

_EPISODE_NUMBER = re.compile(r"[,{;]number:(\d+(?:\.\d+)?)|\.number=(\d+(?:\.\d+)?)")


def parse_episode_numbers(page: str) -> list[str]:
    numbers = {}
    for match in _EPISODE_NUMBER.finditer(page or ""):
        raw = match.group(1) or match.group(2)
        numbers.setdefault(float(raw), raw)
    return [numbers[key] for key in sorted(numbers)]


# --------------------------------------------------------------------------
# Tracks


def _hoisted(page, name, before):
    """Resolve a hoisted variable: ``name=<literal>`` or ``name[i]=<literal>``."""
    head = page[:before]
    entries = {}
    pattern = re.compile(r"(?<![\w$.])" + re.escape(name) + r"(?:\[(\d+)\])?=(?!=)")
    whole = None
    for match in pattern.finditer(head):
        try:
            value, _ = _js_literal(head, match.end())
        except (ValueError, IndexError):
            continue
        if match.group(1) is None:
            whole = value
        else:
            entries[int(match.group(1))] = value
    if entries:
        return [entries[key] for key in sorted(entries)]
    return whole


def _english_subtitle(subtitles):
    english = []
    for entry in subtitles if isinstance(subtitles, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            continue
        language = str(entry.get("language") or "").lower()
        label = str(entry.get("label") or "")
        if language in _ENGLISH or label.lower().startswith("english"):
            english.append(entry)
    for entry in english:
        if entry.get("default") is True:
            return entry["file"]
    return english[0]["file"] if english else ""


def parse_tracks(page: str) -> dict[str, list[MiruroServer]]:
    page = page or ""
    for marker_pos, tracks in _literals_after(page, "tracks:["):
        if not isinstance(tracks, list):
            continue

        def deref(value):
            if isinstance(value, _Ref):
                return _hoisted(page, value.name, marker_pos)
            return value

        result = {}
        for track in tracks:
            track = deref(track)
            if not isinstance(track, dict) or not isinstance(track.get("track"), str):
                continue
            servers = []
            for provider in deref(track.get("providers")) or []:
                provider = deref(provider)
                if not isinstance(provider, dict):
                    continue
                subtitle_url = _english_subtitle(deref(provider.get("subtitles")))
                for server in deref(provider.get("servers")) or []:
                    server = deref(server)
                    if not isinstance(server, dict):
                        continue
                    hls_url = ""
                    for stream in deref(server.get("streams")) or []:
                        stream = deref(stream)
                        if (
                            isinstance(stream, dict)
                            and stream.get("format") == "hls"
                            and isinstance(stream.get("url"), str)
                        ):
                            hls_url = stream["url"]
                            break
                    if not hls_url:
                        continue
                    headers = deref(server.get("headers"))
                    headers = headers if isinstance(headers, dict) else {}
                    referer = headers.get("Referer") or headers.get("referer") or ""
                    origin = headers.get("Origin") or headers.get("origin") or ""
                    servers.append(MiruroServer(
                        name=str(server.get("server") or "server"),
                        referer=referer if isinstance(referer, str) else "",
                        origin=normalize_origin(origin) if isinstance(origin, str) else "",
                        hls_url=hls_url,
                        subtitle_url=subtitle_url,
                    ))
            if servers:
                result.setdefault(track["track"], []).extend(servers)
        if result:
            return result
    return {}
