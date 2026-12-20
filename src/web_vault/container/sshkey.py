"""Dedicated SSH key and the restricted authorized_keys line."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import shutil
import subprocess
from pathlib import Path

COMMENT = "web-vault"


def openssh_tool(name: str, *, which=shutil.which, system_root: str | None = None) -> str | None:
    """Path of an OpenSSH tool (ssh, ssh-keygen), Windows' own OpenSSH first.

    Git for Windows' ssh.exe (MSYS) often comes first in PATH; it parses quoted -o values
    differently ("invalid quotes") and is not what the checks and the docs assume."""
    root = system_root if system_root is not None else os.environ.get("SystemRoot", r"C:\Windows")
    own = Path(root) / "System32" / "OpenSSH" / f"{name}.exe"
    if own.is_file():
        return str(own)
    return which(name)


def key_paths(base: Path) -> tuple[Path, Path]:
    priv = Path(base) / "id_ed25519"
    return priv, priv.with_name("id_ed25519.pub")


def ensure_key(base: Path, runner=subprocess.run, *, keygen: str | None = None) -> str:
    """Return the public key; generate the pair only if missing."""
    priv, pub = key_paths(base)
    if not (priv.exists() and pub.exists()):
        priv.parent.mkdir(parents=True, exist_ok=True)
        for p in (priv, pub):
            p.unlink(missing_ok=True)
        runner(
            [keygen or openssh_tool("ssh-keygen") or "ssh-keygen", "-t", "ed25519", "-N", "", "-C", COMMENT, "-f", str(priv), "-q"],
            check=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    return pub.read_text(encoding="utf-8").strip()


def restrict_acl(priv: Path, runner=subprocess.run) -> None:
    """Private key readable by the current user only (OpenSSH refuses keys others can read).

    Removes inherited ACEs and grants the user full control; raises on failure."""
    user = os.environ.get("USERNAME", "")
    if not user:
        raise OSError("USERNAME is not set")
    runner(["icacls", str(priv), "/inheritance:r", "/grant:r", f"{user}:F"],
           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def _host_matches(field: str, host: str) -> bool:
    if field.startswith("|1|"):  # hashed entry: |1|base64(salt)|base64(hmac-sha1(salt, host))
        try:
            _, _, salt, digest = field.split("|")
            mac = hmac.new(base64.b64decode(salt), host.encode(), hashlib.sha1).digest()
            return hmac.compare_digest(mac, base64.b64decode(digest))
        except ValueError:
            return False
    return host in field.split(",")


def forget_host(known_hosts: Path, host: str) -> None:
    """Drop every entry for host from web-vault's own known_hosts (others stay)."""
    try:
        text = Path(known_hosts).read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    kept = [ln for ln in text.splitlines()
            if not (ln.split() and not ln.startswith("#") and _host_matches(ln.split()[0], host))]
    Path(known_hosts).write_text(_join(kept), encoding="utf-8")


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
