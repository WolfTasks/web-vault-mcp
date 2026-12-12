"""Perform the authenticated request and shape the response Claude gets to see."""

from __future__ import annotations

import base64
import ssl
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

import httpx
import truststore

from web_vault.redact import redact, secret_variants
from web_vault.site import Site
from web_vault.urls import PathRejected, build_url, same_origin

MAX_BODY_CHARS = 80_000
MAX_REDIRECTS = 5
TIMEOUT_S = 30.0
ALLOWED_REQUEST_HEADERS = {
    "accept",
    "accept-language",
    "content-type",
    "x-atlassian-token",
    "x-github-api-version",
}
FORWARDED_RESPONSE_HEADERS = {
    "content-type",
    "location",
    "link",
    "retry-after",
    "x-total",
    "x-total-pages",
    "x-next-page",
}
_TEXT_MARKERS = ("json", "xml", "javascript")


class RequestRejected(ValueError):
    """The request itself is not allowed (e.g. a blocked header)."""


@dataclass
class WebResult:
    status: int
    headers: dict[str, str]
    body: str
    truncated: bool
    note: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def make_client(site: Site) -> httpx.AsyncClient:
    verify: ssl.SSLContext | str = (
        site.ca_file if site.ca_file else truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    )
    return httpx.AsyncClient(
        verify=verify,
        proxy=site.proxy,
        trust_env=True,
        follow_redirects=False,
        timeout=TIMEOUT_S,
    )


def _check_headers(site: Site, headers: dict[str, str] | None) -> dict[str, str]:
    checked: dict[str, str] = {}
    own = (site.header_name or "").lower()
    for name, value in (headers or {}).items():
        lowered = name.lower()
        if lowered == own or lowered not in ALLOWED_REQUEST_HEADERS:
            raise RequestRejected(f"request header not allowed: {name}")
        checked[lowered] = value
    return checked


def _auth_headers(site: Site) -> dict[str, str]:
    if site.auth == "bearer":
        return {"Authorization": f"Bearer {site.secret}"}
    if site.auth == "basic":
        raw = f"{site.username}:{site.secret}".encode()
        return {"Authorization": "Basic " + base64.b64encode(raw).decode()}
    return {site.header_name or "": site.secret}


def _is_text(content_type: str) -> bool:
    ct = content_type.split(";")[0].strip().lower()
    return not ct or ct.startswith("text/") or any(m in ct for m in _TEXT_MARKERS)


def _redirect_target(site: Site, current: httpx.URL, location: str) -> httpx.URL | None:
    """The validated next URL, or None if it is foreign or outside the base path."""
    try:
        target = current.join(location)
        if not same_origin(target, httpx.URL(site.base_url)):
            return None
        base_path = urlsplit(site.base_url).path
        raw = target.raw_path.decode("ascii")
        if not (raw == base_path or raw.startswith((base_path + "/", base_path + "?"))):
            return None
        # build_url prepends the base URL, so hand it the part below the base path.
        rest = raw[len(base_path) :]
        return build_url(site, rest if rest.startswith("/") else "/" + rest)
    except (httpx.InvalidURL, ValueError, UnicodeError):
        return None


def _hint(site: Site) -> str:
    return f"run: web-vault set-secret {site.name}"


def _join(notes: list[str]) -> str | None:
    return "; ".join(notes) if notes else None


async def execute(
    site: Site,
    method: str,
    path: str,
    *,
    query: dict[str, str | list[str]] | None = None,
    headers: dict[str, str] | None = None,
    body: dict | list | str | None = None,
    client: httpx.AsyncClient | None = None,
) -> WebResult:
    extra_headers = _check_headers(site, headers)
    url = build_url(site, path, query)  # raises PathRejected before any I/O
    variants = secret_variants(site)
    owns_client = client is None
    http = client if client is not None else make_client(site)
    try:
        return await _run(http, site, method.upper(), url, extra_headers, body, variants)
    except (httpx.HTTPError, ssl.SSLError, OSError) as e:
        note = redact(f"{type(e).__name__}: {e}", variants)
        return WebResult(0, {}, "", False, note)
    finally:
        if owns_client:
            await http.aclose()


async def _run(
    http: httpx.AsyncClient,
    site: Site,
    method: str,
    url: httpx.URL,
    extra_headers: dict[str, str],
    body: dict | list | str | None,
    variants: list[str],
) -> WebResult:
    redirects = 0
    while True:
        kwargs: dict = {}
        if isinstance(body, str):
            kwargs["content"] = body.encode("utf-8")
        elif body is not None:
            kwargs["json"] = body
        response = await http.request(
            method,
            url,
            headers={**extra_headers, **_auth_headers(site)},
            follow_redirects=False,
            **kwargs,
        )
        location = response.headers.get("location")
        if not (response.is_redirect and location):
            return _shape(site, response, variants, [])
        if method != "GET":
            # Never replay a write (or any non-GET) at a redirect target: Claude must
            # issue a new request, and writes get confirmed again.
            shown = redact(str(response.url.join(location)), variants)
            return _shape(
                site,
                response,
                variants,
                [f"redirect to {shown} not followed (only GET requests follow redirects)"],
            )
        target = _redirect_target(site, url, location)
        if target is None:
            shown = redact(str(response.url.join(location)), variants)
            notes = [f"redirect to {shown} not followed"]
            if not same_origin(response.url.join(location), httpx.URL(site.base_url)):
                notes.append(f"credentials are only sent to the configured site; {_hint(site)}")
            return _shape(site, response, variants, notes)
        if redirects >= MAX_REDIRECTS:
            return _shape(site, response, variants, ["too many redirects"])
        redirects += 1
        url = target


def _shape(
    site: Site, response: httpx.Response, variants: list[str], notes: list[str]
) -> WebResult:
    headers = {
        k.lower(): redact(v, variants)
        for k, v in response.headers.items()
        if k.lower() in FORWARDED_RESPONSE_HEADERS
    }
    text = ""
    truncated = False
    content_type = response.headers.get("content-type", "")
    if not _is_text(content_type):
        size = len(response.content)
        notes.append(f"binary content ({content_type.split(';')[0].strip()}, {size} bytes) omitted")
    else:
        text = redact(response.text, variants)
        if len(text) > MAX_BODY_CHARS:
            text, truncated = text[:MAX_BODY_CHARS], True
            notes.append(
                f"body truncated to {MAX_BODY_CHARS} characters; use pagination or narrower queries"
            )
    if response.status_code == 401:
        notes.append(f"authentication failed; {_hint(site)}")
    if response.status_code == 403:
        notes.append(
            f"access denied: token invalid or missing rights; if the token is wrong, {_hint(site)}"
        )
    note = redact(_join(notes) or "", variants) or None
    return WebResult(response.status_code, headers, text, truncated, note)
