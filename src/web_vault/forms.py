"""Form logic shared by the CLI and the window: presets, token checks, saving, connection test.

No tkinter here, so all of it is unit-testable. Error texts are translated and never contain a token.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace

from web_vault.http_exec import execute
from web_vault.i18n import site_error_text, t
from web_vault.site import Site, SiteError
from web_vault.store import SiteStore

MIN_SECRET_LENGTH = 8

_FIELD_FOR_CODE = {
    "name": "name",
    "auth": "auth",
    "basic_user": "user",
    "header_name": "header_name",
    "read_post_paths": "read_post_paths",
}


@dataclass(frozen=True)
class Preset:
    key: str
    auth: str
    read_post_paths: tuple[str, ...]


PRESETS: dict[str, Preset] = {
    p.key: p
    for p in (
        Preset("jira-dc", "bearer", ("/rest/api/2/search",)),
        Preset("jira-cloud", "basic", ("/rest/api/3/search/jql",)),
        Preset("confluence", "bearer", ()),
        Preset("github", "bearer", ()),  # GraphQL bewusst nicht
        Preset("gitlab", "bearer", ()),
        Preset("wrike", "bearer", ()),
    )
}


class FormError(ValueError):
    """A user-facing error for one form field; ``text`` is translated."""

    def __init__(self, field: str, text: str):
        super().__init__(text)
        self.field = field
        self.text = text


@dataclass
class SiteForm:
    name: str = ""
    url: str = ""
    auth: str = "bearer"
    user: str = ""
    header_name: str = ""
    secret: str = ""
    description: str = ""
    read_only: bool = False
    proxy: str = ""
    ca_file: str = ""
    read_post_paths: str = ""  # one path per line


def check_secret(secret: str) -> None:
    if secret != secret.strip():
        raise FormError("secret", t("secret.whitespace"))
    if "\n" in secret or "\r" in secret:
        raise FormError("secret", t("secret.newline"))
    if len(secret) < MIN_SECRET_LENGTH:
        raise FormError("secret", t("secret.short", min=MIN_SECRET_LENGTH))


def apply_preset(form: SiteForm, key: str) -> SiteForm:
    preset = PRESETS[key]
    return replace(form, auth=preset.auth, read_post_paths="\n".join(preset.read_post_paths))


def enabled_fields(auth: str) -> frozenset[str]:
    fields = {"name", "url", "auth", "secret", "description", "read_only", "proxy", "ca_file", "read_post_paths"}
    if auth == "basic":
        fields.add("user")
    if auth == "header":
        fields.add("header_name")
    return frozenset(fields)


def form_from_site(site: Site) -> SiteForm:
    return SiteForm(
        name=site.name,
        url=site.base_url,
        auth=site.auth,
        user=site.username or "",
        header_name=site.header_name or "",
        description=site.description,
        read_only=site.read_only,
        proxy=site.proxy or "",
        ca_file=site.ca_file or "",
        read_post_paths="\n".join(site.read_post_paths),
    )


def _field_for(e: SiteError) -> str:
    if e.code.startswith("url_"):
        return "url"
    if e.code.startswith("proxy_"):
        return "proxy"
    return _FIELD_FOR_CODE.get(e.code, "name")


def _build(form: SiteForm, name: str, secret: str) -> Site:
    enabled = enabled_fields(form.auth)
    paths = tuple(p.strip() for p in form.read_post_paths.splitlines() if p.strip())
    try:
        return Site(
            name=name,
            base_url=form.url.strip(),
            auth=form.auth,  # type: ignore[arg-type]
            secret=secret,
            description=form.description.strip(),
            read_only=form.read_only,
            read_post_paths=paths,
            username=form.user.strip() or None if "user" in enabled else None,
            header_name=form.header_name.strip() or None if "header_name" in enabled else None,
            ca_file=form.ca_file.strip() or None,
            proxy=form.proxy.strip() or None,
        )
    except SiteError as e:
        raise FormError(_field_for(e), site_error_text(e)) from None


def create_site(store: SiteStore, form: SiteForm) -> Site:
    name = form.name.strip()
    if name in store.names():
        raise FormError("name", t("form.exists", name=name))
    check_secret(form.secret)
    site = _build(form, name, form.secret)
    store.put(site)
    return site


def update_site(store: SiteStore, form: SiteForm, *, name: str | None = None) -> Site:
    """Save changes to an existing site. ``name`` is the stored name (renaming is not possible)."""
    existing = store.get(name if name is not None else form.name)
    if form.secret:
        check_secret(form.secret)
    site = _build(form, existing.name, form.secret or existing.secret)
    store.put(site)
    return site


def replace_secret(store: SiteStore, name: str, secret: str) -> None:
    site = store.get(name)
    check_secret(secret)
    store.put(replace(site, secret=secret))


def connection_test(store: SiteStore, name: str) -> tuple[bool, str]:
    result = asyncio.run(execute(store.get(name), "GET", "/"))
    text = t("test.status", status=result.status)
    if result.note:
        text += "\n" + t("test.note", note=result.note)
    return 200 <= result.status < 400, text
