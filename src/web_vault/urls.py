"""Bind every request URL to the configured site's origin."""

from __future__ import annotations

from urllib.parse import parse_qsl, unquote, urlsplit

import httpx

from web_vault.site import Site

_DEFAULT_PORTS = {"http": 80, "https": 443}
_MAX_DECODE_ROUNDS = 5


class PathRejected(ValueError):
    """The request path could leave the site's origin or base path."""


def _origin(url: httpx.URL) -> tuple[str, str, int | None]:
    scheme = url.scheme.lower()
    return scheme, url.host.lower(), url.port or _DEFAULT_PORTS.get(scheme)


def same_origin(a: httpx.URL, b: httpx.URL) -> bool:
    """True if scheme, host (case-insensitive) and effective port match."""
    return _origin(a) == _origin(b)


def _split_path(path: str) -> tuple[str, str]:
    """Validate ``path`` and return ``(path_without_query, query_string)``."""
    if not path.startswith("/") or path.startswith("//"):
        raise PathRejected("path must start with a single '/'")
    if "#" in path or any(ord(c) < 0x20 or ord(c) == 0x7F for c in path):
        raise PathRejected("path contains forbidden characters")
    raw_path, _, query = path.partition("?")
    # Decode repeatedly so double-encoded tricks (%252e) are caught as well.
    decoded = raw_path
    for _ in range(_MAX_DECODE_ROUNDS):
        nxt = unquote(decoded)
        if nxt == decoded:
            break
        decoded = nxt
    else:
        raise PathRejected("path is encoded too deeply")
    lowered = raw_path.lower()
    if "%2f" in lowered or "%5c" in lowered:
        raise PathRejected("encoded slashes are not allowed in the path")
    if "\\" in decoded or "//" in decoded:
        raise PathRejected("path contains a backslash or an empty segment")
    # Servlet containers strip ";params" before normalising, so "..;" means "..".
    if any(seg.partition(";")[0] in (".", "..") for seg in decoded.split("/")):
        raise PathRejected("path contains '.' or '..' segments")
    return raw_path, query


def build_url(site: Site, path: str, query: dict[str, str | list[str]] | None = None) -> httpx.URL:
    """Build the absolute URL for ``path`` below the site's base URL.

    A query string inside ``path`` and the ``query`` dict are both kept: their
    pairs are appended in that order (repeated keys are not overridden).
    Non-ASCII characters are percent-encoded by httpx.
    """
    raw_path, query_string = _split_path(path)
    pairs = parse_qsl(query_string, keep_blank_values=True)
    for key, value in (query or {}).items():
        for item in [value] if isinstance(value, str) else value:
            pairs.append((key, item))
    base = httpx.URL(site.base_url)
    try:
        url = httpx.URL(site.base_url + raw_path, params=pairs or None)
    except (httpx.InvalidURL, ValueError) as e:
        raise PathRejected("invalid path") from e
    base_path = urlsplit(site.base_url).path
    if not same_origin(url, base) or not (
        url.path == base_path or url.path.startswith(base_path + "/")
    ):
        raise PathRejected("path leaves the site")
    return url


def is_read_post_allowed(site: Site, path: str) -> bool:
    """True if ``path`` (query ignored) exactly equals a configured read_post_path."""
    try:
        raw_path, _ = _split_path(path)
        build_url(site, path)
    except PathRejected:
        return False
    return raw_path in site.read_post_paths
