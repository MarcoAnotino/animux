
#!/usr/bin/env python3
import re
import sys

from extractors import (
    AniDBExtractor,
    AniZoneExtractor,
    AnimeAV1Extractor,
    AnimeFenixExtractor,
    AnimeExtractor,
    AnimeFLVExtractor,
    GogoanimeExtractor,
    JkanimeExtractor,
    MonoschinoExtractor,
    TioAnimeExtractor,
)
from extractors.base import SUPPORTED_SOURCES
from extractors.safety import (
    is_safe_http_url,
    is_safe_language,
    is_safe_origin,
    is_single_line,
)


def parse_command_options(args):
    """Parse shared command options without breaking legacy positional calls."""
    lang = "es"
    dub = False
    positional = []
    index = 0
    while index < len(args):
        value = args[index]
        if value == "--dub":
            dub = True
        elif value == "--lang":
            index += 1
            if index >= len(args) or args[index] not in {"es", "en"}:
                raise ValueError("--lang requiere 'es' o 'en'.")
            lang = args[index]
        else:
            positional.append(value)
        index += 1
    return lang, dub, positional


SERVER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,95}$")


def validate_server_id(value):
    value = str(value or "").strip().lower()
    if value == "auto" or SERVER_ID_RE.fullmatch(value):
        return value
    raise ValueError(
        "--server requiere 'auto' o un identificador de servidor válido."
    )


def parse_server_command_options(args):
    """Parse server selection while preserving parse_command_options."""
    server = "auto"
    shared = []
    index = 0
    while index < len(args):
        value = args[index]
        if value == "--server":
            index += 1
            if index >= len(args):
                raise ValueError("--server requiere un identificador.")
            server = validate_server_id(args[index])
        else:
            shared.append(value)
        index += 1
    lang, dub, positional = parse_command_options(shared)
    return lang, dub, server, positional


def validate_source_id(value):
    value = str(value or "").strip().lower()
    if value == "auto" or value in SUPPORTED_SOURCES:
        return value
    raise ValueError(
        "--source requiere 'auto' o un identificador de fuente compatible."
    )


def parse_episode_command_options(args):
    """Parse source and server layers without changing the legacy parser."""
    source = "auto"
    remaining = []
    index = 0
    while index < len(args):
        if args[index] == "--source":
            index += 1
            if index >= len(args):
                raise ValueError("--source requiere un identificador.")
            source = validate_source_id(args[index])
        else:
            remaining.append(args[index])
        index += 1
    lang, dub, server, positional = parse_server_command_options(remaining)
    return lang, dub, source, server, positional


def parse_playback_command_options(args):
    stream_profile = "default"
    quality = "best"
    preferred_server = ""
    remaining = []
    index = 0
    while index < len(args):
        value = args[index]
        if value in {
            "--stream-profile", "--quality", "--prefer-server"
        }:
            index += 1
            if index >= len(args):
                raise ValueError(f"{value} requiere un valor.")
            if value == "--stream-profile":
                stream_profile = args[index]
                if stream_profile not in {
                    "default", "stable", "low-latency"
                }:
                    raise ValueError(
                        "--stream-profile requiere default, stable "
                        "o low-latency."
                    )
            elif value == "--quality":
                quality = args[index]
            else:
                preferred_server = validate_server_id(args[index])
        else:
            remaining.append(value)
        index += 1
    lang, dub, source, server, positional = (
        parse_episode_command_options(remaining)
    )
    return (
        lang,
        dub,
        source,
        server,
        stream_profile,
        quality,
        preferred_server,
        positional,
    )


# Provider values reach the shell as "key >value" lines and from there the
# player's command line: each field must be one line, URLs must be http(s)
# without whitespace (SEC-02 in docs/security/SECURITY_AUDIT.md).
_URL_FIELDS = ("referer", "subtitle_url", "episode_url", "series_url")
_LANGUAGE_FIELDS = ("audio_lang", "subtitle_lang")


def require_stream_url(url):
    if not is_safe_http_url(url):
        raise ValueError("el proveedor devolvió una URL de stream inválida")
    return url


def _safe_field(key, value):
    if not value or not isinstance(value, str):
        return None
    if key in _URL_FIELDS:
        return value if is_safe_http_url(value) else None
    if key == "origin":
        return value if is_safe_origin(value) else None
    if key in _LANGUAGE_FIELDS:
        return value if is_safe_language(value) else None
    return value if is_single_line(value) else None


def print_episode_result(result, include_server=False):
    """Keep the legacy stream line stable; append metadata only when opted in."""
    url = require_stream_url(result.get("url"))
    format_label = "best"
    if result.get("extractor") == "gogoanime" and _safe_field("format_id", result.get("format_id")):
        format_label = result["format_id"]
    lines = [format_label + " >" + url]
    keys = []
    if result.get("extractor") == "gogoanime":
        keys += ["format_id", "ext", "episode_url", "series_url"]
    keys += ["referer", "origin", "audio_lang", "subtitle_url", "subtitle_lang"]
    if include_server:
        keys += [
            "candidate_id",
            "server_id",
            "server_label",
            "source",
            "source_label",
            "matched_title",
            "stable_quality",
            "quality_reason",
        ]
    for key in keys:
        value = _safe_field(key, result.get(key))
        if value is not None:
            lines.append(f"{key} >{value}")
    print("\n".join(lines))
    extractor_name = result.get("extractor")
    if _safe_field("extractor", extractor_name):
        print("extractor >" + extractor_name, file=sys.stderr)


def hls_proxy_command(args):
    """hls-proxy [--referer URL] [--origin ORIGIN] [--idle-timeout SECS] [--workers N] [--ahead N] <url>"""
    from extractors.hls_proxy import run_proxy

    options = {"referer": "", "origin": "", "idle_timeout": 900.0, "workers": 6, "ahead": 8}
    converters = {
        "--referer": ("referer", str),
        "--origin": ("origin", str),
        "--idle-timeout": ("idle_timeout", float),
        "--workers": ("workers", int),
        "--ahead": ("ahead", int),
    }
    positional = []
    index = 0
    while index < len(args):
        flag = args[index]
        if flag in converters and index + 1 < len(args):
            name, convert = converters[flag]
            try:
                options[name] = convert(args[index + 1])
            except ValueError:
                print(f"hls-proxy: invalid value for {flag}", file=sys.stderr)
                return 2
            index += 2
            continue
        positional.append(flag)
        index += 1
    if len(positional) != 1 or not positional[0].startswith(("http://", "https://")):
        print(
            "Usage: extractor.py hls-proxy [--referer URL] [--origin ORIGIN] [--idle-timeout SECS] "
            "[--workers N] [--ahead N] <url>",
            file=sys.stderr,
        )
        return 2
    options["workers"] = max(1, min(options["workers"], 16))
    options["ahead"] = max(0, min(options["ahead"], 32))
    return run_proxy(positional[0], **options)


def main():
    if len(sys.argv) < 2:
        print("Usage: extractor.py <url> [fallback-url ...]", file=sys.stderr)
        print("       extractor.py search [--lang en|es] [--dub] <title>", file=sys.stderr)
        print("       extractor.py episodes [--lang en|es] [--dub] <id>", file=sys.stderr)
        print("       extractor.py sources [--lang en|es] [--dub] <id> <episode> [title]", file=sys.stderr)
        print("       extractor.py servers [--lang en|es] [--dub] [--source id] <id> <episode> [title]", file=sys.stderr)
        print("       extractor.py episode [--lang en|es] [--dub] [--source id] [--server id] <id> <episode> [title]", file=sys.stderr)
        print("       extractor.py hls-proxy [--referer URL] [--origin ORIGIN] [--idle-timeout SECS] <url>", file=sys.stderr)
        return 1

    args = sys.argv[1:]
    if args[0] == "hls-proxy":
        return hls_proxy_command(args[1:])

    extractor = AnimeExtractor()

    if args[0] in {"search", "episodes", "sources", "servers", "episode"}:
        command = args.pop(0)

        try:
            if command in {"servers", "episode"}:
                (
                    lang,
                    dub,
                    source,
                    server,
                    stream_profile,
                    quality,
                    preferred_server,
                    args,
                ) = parse_playback_command_options(args)
            else:
                lang, dub, args = parse_command_options(args)
                server = "auto"
                source = "auto"
                stream_profile = "default"
                quality = "best"
                preferred_server = ""
            if command == "search":
                if not args:
                    raise ValueError("Falta el título para buscar.")

                query = " ".join(args)
                for result in extractor.search(query, dub=dub, lang=lang):
                    identifier = str(result["id"]).replace("\t", " ").replace("\n", " ")
                    title = str(result["title"]).replace("\t", " ").replace("\n", " ")
                    total = result.get("total_episodes", 0)
                    try:
                        total_value = int(total)
                    except (TypeError, ValueError):
                        total_value = 0
                    suffix = f" ({total_value} episodes)" if total_value > 0 else ""
                    print(f"{identifier}\t{title}{suffix}")

            elif command == "episodes":
                if len(args) != 1:
                    raise ValueError("episodes requiere exactamente un identificador.")

                for number in extractor.list_episodes(
                    args[0], dub=dub, lang=lang
                ):
                    print(number)

            elif command == "sources":
                if len(args) < 2:
                    raise ValueError(
                        "sources requiere un identificador y un episodio."
                    )
                identifier, number = args[:2]
                title = " ".join(args[2:]) if len(args) > 2 else None
                for candidate in extractor.list_episode_sources(
                    identifier,
                    number,
                    dub=dub,
                    title=title,
                    lang=lang,
                ):
                    print("\t".join(candidate.public_fields()))

            elif command == "servers":
                if len(args) < 2:
                    raise ValueError(
                        "servers requiere un identificador y un episodio."
                    )
                identifier, number = args[:2]
                title = " ".join(args[2:]) if len(args) > 2 else None
                if source != "auto":
                    sources = extractor.list_episode_sources(
                        identifier,
                        number,
                        dub=dub,
                        title=title,
                        lang=lang,
                    )
                    selected = next(
                        (
                            item for item in sources
                            if item.source_id == source
                            and item.available
                        ),
                        None,
                    )
                    if selected is None:
                        raise RuntimeError(
                            f"{source}: episodio no disponible."
                        )
                    identifier = selected.anime_id
                candidates = extractor.list_episode_servers(
                    identifier,
                    number,
                    dub=dub,
                    title=title,
                    lang=lang,
                )
                for candidate in candidates:
                    print("\t".join(candidate.public_fields()))

            else:
                if len(args) < 2:
                    raise ValueError("episode requiere un identificador y un episodio.")

                identifier, number = args[:2]
                title = " ".join(args[2:]) if len(args) > 2 else None
                result = extractor.get_episode(
                    identifier,
                    number,
                    dub=dub,
                    title=title,
                    lang=lang,
                    server=server,
                    source=source,
                    stream_profile=stream_profile,
                    quality=quality,
                    preferred_server=preferred_server,
                )
                print_episode_result(
                    result,
                    include_server=(
                        server != "auto"
                        or source != "auto"
                        or stream_profile != "default"
                        or quality == "stable"
                    ),
                )

        except Exception as exc:
            print(f"[animux] {command} falló: {exc}", file=sys.stderr)
            return 1

        return 0

    for url in args:
        try:
            data = extractor.extract(url)
            formats = data.get("formats", []) if data else []
            if not formats:
                raise RuntimeError("No se encontraron formatos de video válidos.")
            selected = formats[0]
            format_label = "best"
            if data.get("extractor") == "gogoanime" and _safe_field("format_id", selected.get("format_id")):
                format_label = selected["format_id"]
            print(format_label + " >" + require_stream_url(selected.get("url")))
            return 0
        except Exception as exc:
            print(f"[animux] Fallo en {url}: {exc}", file=sys.stderr)

    print("[animux] Ningún extractor interno devolvió un stream válido.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())


