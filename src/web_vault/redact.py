"""Redaction of known secrets from any text returned to Claude."""

from __future__ import annotations

import base64
from urllib.parse import quote, quote_plus

from web_vault.site import Site

REDACTED = "[REDACTED]"


def _base64_forms(data: bytes) -> list[str]:
    forms = [base64.b64encode(data).decode(), base64.urlsafe_b64encode(data).decode()]
    return forms + [f.rstrip("=") for f in forms]


def secret_variants(site: Site) -> list[str]:
    """Every form in which the secret may show up, longest first, without empties/duplicates."""
    secret = site.secret
    variants = [secret, quote(secret), quote_plus(secret), *_base64_forms(secret.encode())]
    if site.auth == "basic":
        variants += _base64_forms(f"{site.username}:{secret}".encode())
    return sorted({v for v in variants if v}, key=len, reverse=True)


def redact(text: str, variants: list[str]) -> str:
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            text = text.replace(variant, REDACTED)
    return text
