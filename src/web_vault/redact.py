"""Redaction of known secrets from any text returned to Claude."""

from __future__ import annotations

import base64
import json
import re
from urllib.parse import quote, quote_plus

from web_vault.site import Site

REDACTED = "[REDACTED]"


def _base64_forms(data: bytes) -> list[str]:
    forms = [base64.b64encode(data).decode(), base64.urlsafe_b64encode(data).decode()]
    return forms + [f.rstrip("=") for f in forms]


def secret_variants(site: Site) -> list[str]:
    """Every form in which the secret may show up, longest first, without empties/duplicates."""
    secret = site.secret
    percent = [quote(secret), quote(secret, safe=""), quote_plus(secret)]
    lowercase_hex = [re.sub(r"%[0-9A-F]{2}", lambda m: m.group().lower(), v) for v in percent]
    json_forms = [json.dumps(secret, ensure_ascii=a)[1:-1] for a in (True, False)]
    json_forms += [f.replace("/", "\\/") for f in json_forms]
    variants = [secret, *percent, *lowercase_hex, *json_forms, *_base64_forms(secret.encode())]
    if site.auth == "basic":
        variants += _base64_forms(f"{site.username}:{secret}".encode())
    return sorted({v for v in variants if v}, key=len, reverse=True)


def redact(text: str, variants: list[str]) -> str:
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            text = text.replace(variant, REDACTED)
    return text
