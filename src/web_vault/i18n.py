"""German/English user-facing texts. German if the Windows UI language is German, else English."""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from web_vault.site import SiteError

Language = Literal["de", "en"]

LANG_GERMAN = 0x07

MESSAGES: dict[str, dict[str, str]] = {
    "de": {
        "site.name": "Ungültiger Name: nur a–z, 0–9 und '-', 1–64 Zeichen, beginnend mit Buchstabe oder Ziffer.",
        "site.auth": "Unbekannte Anmeldeart.",
        "site.basic_user": "Für die Anmeldeart Basic wird ein Benutzername benötigt.",
        "site.header_name": "Für die Anmeldeart „eigener Header“ wird ein Header-Name benötigt.",
        "site.read_post_paths": "Lese-POST-Pfade müssen mit '/' beginnen.",
        "site.url_invalid": "Die Adresse ist ungültig.",
        "site.url_host": "Die Adresse braucht einen Host, z. B. https://jira.firma.example.",
        "site.url_scheme": "Die Adresse muss mit https:// beginnen (http nur für localhost).",
        "site.url_credentials": "Die Adresse darf keine Zugangsdaten enthalten.",
        "site.url_query": "Die Adresse darf weder '?' noch '#' enthalten.",
        "site.proxy_invalid": "Die Proxy-Adresse ist ungültig.",
        "site.proxy_scheme": "Der Proxy muss eine http-, https- oder socks5-Adresse mit Host sein.",
        "site.proxy_credentials": "Der Proxy darf keine Zugangsdaten enthalten (user:pass@).",
        "secret.whitespace": "Das Token beginnt oder endet mit Leerzeichen/Zeilenumbruch (Einfüge-Fehler?).",
        "secret.newline": "Das Token enthält einen Zeilenumbruch (Einfüge-Fehler?).",
        "secret.short": "Das Token ist zu kurz (mindestens {min} Zeichen).",
    },
    "en": {
        "site.name": "Invalid name: only a–z, 0–9 and '-', 1–64 characters, starting with a letter or digit.",
        "site.auth": "Unknown authentication type.",
        "site.basic_user": "Basic authentication needs a username.",
        "site.header_name": "Custom header authentication needs a header name.",
        "site.read_post_paths": "Read POST paths must start with '/'.",
        "site.url_invalid": "The address is invalid.",
        "site.url_host": "The address needs a host, e.g. https://jira.example.com.",
        "site.url_scheme": "The address must start with https:// (http only for localhost).",
        "site.url_credentials": "The address must not contain credentials.",
        "site.url_query": "The address must not contain '?' or '#'.",
        "site.proxy_invalid": "The proxy address is invalid.",
        "site.proxy_scheme": "The proxy must be an http, https or socks5 address with a host.",
        "site.proxy_credentials": "The proxy must not contain credentials (user:pass@).",
        "secret.whitespace": "The token starts or ends with a space or line break (paste error?).",
        "secret.newline": "The token contains a line break (paste error?).",
        "secret.short": "The token is too short (at least {min} characters).",
    },
}


def _windows_ui_is_german() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == LANG_GERMAN  # type: ignore[attr-defined]


def detect_language() -> Language:
    override = os.environ.get("WEB_VAULT_LANG", "").lower()
    if override in ("de", "en"):
        return override  # type: ignore[return-value]
    return "de" if _windows_ui_is_german() else "en"


def t(key: str, **kwargs) -> str:
    text = MESSAGES[detect_language()][key]
    return text.format(**kwargs) if kwargs else text


def site_error_text(e: SiteError) -> str:
    return t(f"site.{e.code}")
