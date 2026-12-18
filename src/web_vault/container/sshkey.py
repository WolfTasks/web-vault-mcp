"""Dedicated SSH key and the restricted authorized_keys line."""
from __future__ import annotations

import subprocess
from pathlib import Path

COMMENT = "web-vault"


def key_paths(base: Path) -> tuple[Path, Path]:
    priv = Path(base) / "id_ed25519"
    return priv, priv.with_name("id_ed25519.pub")


def ensure_key(base: Path, runner=subprocess.run) -> str:
    """Return the public key; generate the pair only if missing."""
    priv, pub = key_paths(base)
    if not (priv.exists() and pub.exists()):
        priv.parent.mkdir(parents=True, exist_ok=True)
        for p in (priv, pub):
            p.unlink(missing_ok=True)
        runner(
            ["ssh-keygen", "-t", "ed25519", "-N", "", "-C", COMMENT, "-f", str(priv), "-q"],
            check=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    return pub.read_text(encoding="utf-8").strip()


def authorized_line(pub: str, port: int) -> str:
    parts = pub.split()
    return f'restrict,port-forwarding,permitlisten="127.0.0.1:{port}" {parts[0]} {parts[1]} {COMMENT}'


def _is_ours(line: str) -> bool:
    fields = line.split()
    return bool(fields) and not line.lstrip().startswith("#") and fields[-1] == COMMENT


def _join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n" if lines else ""


def strip_authorized(text: str) -> str:
    return _join([ln for ln in text.splitlines() if not _is_ours(ln)])


def merge_authorized(text: str, line: str) -> str:
    kept = [ln for ln in text.splitlines() if not _is_ours(ln)]
    return _join(kept + [line])
