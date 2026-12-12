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
        "form.exists": "Die Seite '{name}' gibt es bereits.",
        "test.status": "Status: {status}",
        "test.note": "Hinweis: {note}",
        "preset.none": "(keine)",
        "preset.jira-dc": "Jira Data Center / Server",
        "preset.jira-dc.hint": "Personal Access Token als Token, Anmeldeart Bearer.",
        "preset.jira-cloud": "Jira Cloud",
        "preset.jira-cloud.hint": "E-Mail-Adresse als Benutzer, API-Token als Token (id.atlassian.com).",
        "preset.confluence": "Confluence",
        "preset.confluence.hint": "Data Center: Personal Access Token (Bearer). Cloud: wie Jira Cloud mit Basic.",
        "preset.github": "GitHub",
        "preset.github.hint": "Adresse https://api.github.com, Fine-grained Token als Token.",
        "preset.gitlab": "GitLab",
        "preset.gitlab.hint": "Personal Access Token als Token (Bearer) oder eigener Header PRIVATE-TOKEN.",
        "preset.wrike": "Wrike",
        "preset.wrike.hint": "Adresse https://www.wrike.com, permanentes Token als Token.",
        "cli.exists": "Die Seite '{name}' existiert bereits; zum Ändern des Tokens: web-vault set-secret {name}",
        "cli.prompt_secret": "Token für '{name}' (Eingabe verdeckt): ",
        "cli.prompt_new_secret": "Neues Token für '{name}' (Eingabe verdeckt): ",
        "cli.invalid_site": "Ungültige Seitenkonfiguration: {error}",
        "cli.saved": "Seite '{name}' gespeichert.",
        "cli.secret_replaced": "Token für '{name}' ersetzt.",
        "cli.removed": "Seite '{name}' entfernt.",
        "cli.no_sites": "Keine Seiten konfiguriert.",
        "cli.list_line": "{name}  {url}  auth={auth}  read_only={read_only}",
        "cli.yes": "ja",
        "cli.no": "nein",
        "cli.unknown": "Unbekannte Seite '{name}'. Verfügbar: {available}",
        "cli.none": "(keine)",
        "cli.error": "Fehler: {error}",
        "cli.purge_prompt": "Alle {count} Seiten samt Token löschen? [j/N] ",
        "cli.purged": "{count} Seiten gelöscht.",
        "cli.purge_cancelled": "Abgebrochen, nichts gelöscht.",
        "gui.new": "Neu",
        "gui.edit": "Bearbeiten",
        "gui.replace_secret": "Token ersetzen",
        "gui.test": "Testen",
        "gui.remove": "Entfernen",
        "gui.save": "Speichern",
        "gui.cancel": "Abbrechen",
        "gui.new_title": "Neue Seite",
        "gui.edit_title": "Seite bearbeiten",
        "gui.secret_title": "Token ersetzen: {name}",
        "gui.preset": "Vorlage",
        "gui.name": "Name",
        "gui.url": "Adresse",
        "gui.auth": "Anmeldeart",
        "gui.auth.bearer": "Bearer",
        "gui.auth.basic": "Basic",
        "gui.auth.header": "eigener Header",
        "gui.user": "Benutzer",
        "gui.header_name": "Header-Name",
        "gui.secret": "Token",
        "gui.secret_keep": "Leer lassen, um das gespeicherte Token zu behalten.",
        "gui.description": "Beschreibung",
        "gui.read_only": "Nur lesen",
        "gui.advanced": "Erweitert …",
        "gui.proxy": "Proxy",
        "gui.ca_file": "CA-Datei",
        "gui.browse": "Datei wählen …",
        "gui.read_post_paths": "Lese-POST-Pfade\n(eine Zeile je Pfad)",
        "gui.site_gone": "Diese Seite gibt es nicht mehr.",
        "gui.unexpected_error": "Unerwarteter Fehler ({error}). Es wurde nichts weiter geändert.",
        "gui.col.name": "Name",
        "gui.col.url": "Adresse",
        "gui.col.auth": "Anmeldung",
        "gui.col.read_only": "Nur lesen",
        "gui.remove_confirm": "Seite '{name}' samt Token wirklich entfernen?",
        "gui.test_title": "Verbindungstest: {name}",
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
        "form.exists": "The site '{name}' already exists.",
        "test.status": "Status: {status}",
        "test.note": "Note: {note}",
        "preset.none": "(none)",
        "preset.jira-dc": "Jira Data Center / Server",
        "preset.jira-dc.hint": "Personal access token as token, authentication Bearer.",
        "preset.jira-cloud": "Jira Cloud",
        "preset.jira-cloud.hint": "Email address as user, API token as token (id.atlassian.com).",
        "preset.confluence": "Confluence",
        "preset.confluence.hint": "Data Center: personal access token (Bearer). Cloud: like Jira Cloud with Basic.",
        "preset.github": "GitHub",
        "preset.github.hint": "Address https://api.github.com, fine-grained token as token.",
        "preset.gitlab": "GitLab",
        "preset.gitlab.hint": "Personal access token as token (Bearer) or custom header PRIVATE-TOKEN.",
        "preset.wrike": "Wrike",
        "preset.wrike.hint": "Address https://www.wrike.com, permanent token as token.",
        "cli.exists": "The site '{name}' already exists; to change its token: web-vault set-secret {name}",
        "cli.prompt_secret": "Token for '{name}' (input hidden): ",
        "cli.prompt_new_secret": "New token for '{name}' (input hidden): ",
        "cli.invalid_site": "Invalid site configuration: {error}",
        "cli.saved": "Site '{name}' saved.",
        "cli.secret_replaced": "Token for '{name}' replaced.",
        "cli.removed": "Site '{name}' removed.",
        "cli.no_sites": "No sites configured.",
        "cli.list_line": "{name}  {url}  auth={auth}  read_only={read_only}",
        "cli.yes": "yes",
        "cli.no": "no",
        "cli.unknown": "Unknown site '{name}'. Available: {available}",
        "cli.none": "(none)",
        "cli.error": "Error: {error}",
        "cli.purge_prompt": "Delete all {count} sites including their tokens? [y/N] ",
        "cli.purged": "{count} sites deleted.",
        "cli.purge_cancelled": "Cancelled, nothing deleted.",
        "gui.new": "New",
        "gui.edit": "Edit",
        "gui.replace_secret": "Replace token",
        "gui.test": "Test",
        "gui.remove": "Remove",
        "gui.save": "Save",
        "gui.cancel": "Cancel",
        "gui.new_title": "New site",
        "gui.edit_title": "Edit site",
        "gui.secret_title": "Replace token: {name}",
        "gui.preset": "Template",
        "gui.name": "Name",
        "gui.url": "Address",
        "gui.auth": "Authentication",
        "gui.auth.bearer": "Bearer",
        "gui.auth.basic": "Basic",
        "gui.auth.header": "Custom header",
        "gui.user": "User",
        "gui.header_name": "Header name",
        "gui.secret": "Token",
        "gui.secret_keep": "Leave empty to keep the stored token.",
        "gui.description": "Description",
        "gui.read_only": "Read only",
        "gui.advanced": "Advanced …",
        "gui.proxy": "Proxy",
        "gui.ca_file": "CA file",
        "gui.browse": "Browse …",
        "gui.read_post_paths": "Read POST paths\n(one path per line)",
        "gui.site_gone": "This site no longer exists.",
        "gui.unexpected_error": "Unexpected error ({error}). Nothing else was changed.",
        "gui.col.name": "Name",
        "gui.col.url": "Address",
        "gui.col.auth": "Authentication",
        "gui.col.read_only": "Read only",
        "gui.remove_confirm": "Really remove site '{name}' including its token?",
        "gui.test_title": "Connection test: {name}",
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
