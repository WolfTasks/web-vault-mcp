"""Site model: one configured website with its credentials."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Literal
from urllib.parse import urlsplit

INDEX_KEY = "__index__"
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class SiteError(ValueError):
    """Invalid site configuration; ``code`` names the rule for translated messages."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Site:
    name: str
    base_url: str
    auth: Literal["bearer", "basic", "header"]
    secret: str = field(repr=False)
    description: str = ""
    read_only: bool = False
    read_post_paths: tuple[str, ...] = ()
    username: str | None = None
    header_name: str | None = None
    ca_file: str | None = None
    proxy: str | None = None

    def __post_init__(self) -> None:
        if not _NAME_RE.fullmatch(self.name) or self.name == INDEX_KEY:
            raise SiteError("name", "invalid site name: use a-z, 0-9 and '-', 1-64 characters")
        object.__setattr__(self, "base_url", self._validate_url(self.base_url))
        if self.auth not in ("bearer", "basic", "header"):
            raise SiteError("auth", f"invalid auth type: {self.auth!r}")
        if self.auth == "basic" and not self.username:
            raise SiteError("basic_user", "auth 'basic' requires a username")
        if self.auth == "header" and not self.header_name:
            raise SiteError("header_name", "auth 'header' requires a header_name")
        if self.proxy is not None:
            self._validate_proxy(self.proxy)
        object.__setattr__(self, "read_post_paths", tuple(self.read_post_paths))
        if any(not p.startswith("/") for p in self.read_post_paths):
            raise SiteError("read_post_paths", "read_post_paths must start with '/'")

    @staticmethod
    def _validate_url(url: str) -> str:
        try:
            parts = urlsplit(url)
            host = parts.hostname
            parts.port  # noqa: B018 - raises ValueError on a bad port
        except ValueError as e:
            raise SiteError("url_invalid", "invalid base_url") from e
        if not host:
            raise SiteError("url_host", "base_url needs a host")
        if parts.scheme == "https":
            pass
        elif parts.scheme == "http" and host in _LOCAL_HOSTS:
            pass
        else:
            raise SiteError("url_scheme", "base_url must use https (http only for localhost)")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise SiteError("url_credentials", "base_url must not contain credentials")
        if parts.query or parts.fragment or "?" in url or "#" in url:
            raise SiteError("url_query", "base_url must not contain query or fragment")
        return url.rstrip("/")

    @staticmethod
    def _validate_proxy(proxy: str) -> None:
        # Messages never include the value: it could carry credentials.
        try:
            parts = urlsplit(proxy)
            host = parts.hostname
            parts.port  # noqa: B018 - raises ValueError on a bad port
        except ValueError as e:
            raise SiteError("proxy_invalid", "invalid proxy URL") from e
        if parts.scheme not in ("http", "https", "socks5") or not host:
            raise SiteError("proxy_scheme", "proxy must be an http, https or socks5 URL with a host")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise SiteError("proxy_credentials", "proxy must not contain credentials (user:pass@)")

    def to_json(self) -> str:
        data = asdict(self)
        data.pop("name")
        data["read_post_paths"] = list(self.read_post_paths)
        return json.dumps(data)

    @classmethod
    def from_json(cls, name: str, raw: str) -> Site:
        data = json.loads(raw)
        data["read_post_paths"] = tuple(data.get("read_post_paths", ()))
        return cls(name=name, **data)

    def public_view(self) -> dict:
        parts = urlsplit(self.base_url)
        data = asdict(self)
        data.pop("secret")
        data["base_url"] = f"{parts.netloc}{parts.path}"
        data["read_post_paths"] = list(self.read_post_paths)
        return data
