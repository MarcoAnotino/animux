"""Validation for values that come from providers (untrusted input).

Shared by the desktop CLI and the Android facade. Every URL a provider hands
us is checked here before it reaches a player, a subprocess or the network
layer: http(s) only, one line, no whitespace, bounded length.
"""

from __future__ import annotations

import ipaddress
import re
import urllib.parse

MAX_URL_LENGTH = 8192
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})?$")


def has_control_or_space(value: str) -> bool:
    return any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in value)


def is_safe_http_url(value, *, https_only: bool = False) -> bool:
    """True for an absolute http(s) URL with a host, no whitespace or control characters."""
    if not isinstance(value, str) or not value or len(value) > MAX_URL_LENGTH:
        return False
    if has_control_or_space(value):
        return False
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    allowed = {"https"} if https_only else {"http", "https"}
    return parts.scheme.lower() in allowed and bool(parts.hostname)


def is_safe_origin(value) -> bool:
    """An HTTP Origin: scheme://host[:port] and nothing else (no path, query, comma, credentials)."""
    if not is_safe_http_url(value) or "," in value:
        return False
    parts = urllib.parse.urlsplit(value)
    return (
        parts.path in ("", "/")
        and not parts.query
        and not parts.fragment
        and parts.username is None
        and parts.password is None
    )


def is_safe_language(value) -> bool:
    return isinstance(value, str) and bool(_LANGUAGE.match(value))


def is_single_line(value) -> bool:
    return isinstance(value, str) and not any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)


def is_private_host(host) -> bool:
    """Loopback, private, link-local, multicast, reserved or unspecified hosts (SSRF targets).

    Only literal addresses and localhost names are recognized; public names are allowed.
    """
    if not host:
        return True
    name = str(host).strip("[]").rstrip(".").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    if getattr(address, "ipv4_mapped", None) is not None:
        address = address.ipv4_mapped
    return (
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def is_safe_upstream_url(value) -> bool:
    """A URL a proxy or fetcher may request on the user's behalf: http(s) to a public host."""
    return is_safe_http_url(value) and not is_private_host(urllib.parse.urlsplit(value).hostname)


# -- network ---------------------------------------------------------------
#
# urllib's default opener also speaks file:, ftp: and data:. A URL taken from a
# provider page or playlist must never read a local file, so every fetch goes
# through an opener that only has the HTTP(S) handlers.

import urllib.error  # noqa: E402
import urllib.request  # noqa: E402


class HttpOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follows redirects only to http(s) URLs accepted by `allow(url)`."""

    def __init__(self, allow=None):
        super().__init__()
        self._allow = allow or is_safe_http_url

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self._allow(newurl):
            raise urllib.error.HTTPError(newurl, code, "redirect blocked", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_only_opener(*handlers, redirect_handler=None):
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler(),
        urllib.request.UnknownHandler(),
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        redirect_handler or HttpOnlyRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
        *handlers,
    ):
        opener.add_handler(handler)
    return opener


_DEFAULT_OPENER = http_only_opener()


def urlopen(request, timeout):
    """urllib.request.urlopen restricted to http(s); certificates are verified (default context)."""
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    if not is_safe_http_url(url):
        raise ValueError("URL bloqueada: solo se permiten http(s)")
    return _DEFAULT_OPENER.open(request, timeout=timeout)


def read_limited(response, limit):
    """Read at most `limit` bytes; a longer body is an error, not a truncated success."""
    body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("respuesta demasiado grande")
    return body
