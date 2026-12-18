"""Keyring-backed storage of sites (service 'web-vault-mcp')."""

from __future__ import annotations

import json

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from web_vault.site import _NAME_RE, INDEX_KEY, Site

SERVICE = "web-vault-mcp"
CONTAINER_KEY = "__container_key__"  # container-mode connection key (see container.config)


class SiteNotFound(KeyError):
    def __init__(self, name: str, available: list[str]):
        super().__init__(name)
        self.name = name
        self.available = available

    def __str__(self) -> str:
        return f"unknown site {self.name!r}; available: {', '.join(self.available) or '(none)'}"


class SiteStore:
    def __init__(self, backend: KeyringBackend | None = None):
        self._kr = backend if backend is not None else keyring.get_keyring()

    def names(self) -> list[str]:
        raw = self._kr.get_password(SERVICE, INDEX_KEY)
        return sorted(json.loads(raw)) if raw else []

    def _write_index(self, names: list[str]) -> None:
        self._kr.set_password(SERVICE, INDEX_KEY, json.dumps(sorted(set(names))))

    def get(self, name: str) -> Site:
        valid = _NAME_RE.fullmatch(name) is not None and name != INDEX_KEY
        raw = self._kr.get_password(SERVICE, name) if valid else None
        if raw is None:
            raise SiteNotFound(name, self.names())
        return Site.from_json(name, raw)

    def put(self, site: Site) -> None:
        self._kr.set_password(SERVICE, site.name, site.to_json())
        self._write_index([*self.names(), site.name])

    def remove(self, name: str) -> None:
        names = self.names()
        if name not in names:
            raise SiteNotFound(name, names)
        try:
            self._kr.delete_password(SERVICE, name)
        except PasswordDeleteError:
            pass
        self._write_index([n for n in names if n != name])

    def purge(self) -> int:
        """Delete every site, the index and the container-mode connection key; entries
        already missing are ignored. Returns the number of sites."""
        names = self.names()
        for key in [*names, INDEX_KEY, CONTAINER_KEY]:
            try:
                self._kr.delete_password(SERVICE, key)
            except PasswordDeleteError:
                pass
        return len(names)
