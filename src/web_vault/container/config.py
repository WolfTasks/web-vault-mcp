"""Container-mode settings file and the bearer connection key."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from web_vault.store import CONTAINER_KEY, SERVICE

KEY_NAME = CONTAINER_KEY
DEFAULT_PORT = 8765


def app_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "web-vault-mcp"


def _config_path(path: Path | None) -> Path:
    return path if path is not None else app_dir() / "container.json"


@dataclass
class ContainerConfig:
    distro: str
    container: str
    container_user: str
    wsl_user: str
    port: int = DEFAULT_PORT


def load_config(path: Path | None = None) -> ContainerConfig | None:
    try:
        data = json.loads(_config_path(path).read_text(encoding="utf-8"))
        cfg = ContainerConfig(
            distro=data["distro"],
            container=data["container"],
            container_user=data["container_user"],
            wsl_user=data["wsl_user"],
            port=data.get("port", DEFAULT_PORT),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    texts = (cfg.distro, cfg.container, cfg.container_user, cfg.wsl_user)
    if not all(isinstance(t, str) for t in texts):
        return None
    if type(cfg.port) is not int or not 1024 <= cfg.port <= 65535:
        return None
    return cfg


def save_config(cfg: ContainerConfig, path: Path | None = None) -> None:
    target = _config_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")


def delete_config(path: Path | None = None) -> None:
    _config_path(path).unlink(missing_ok=True)


def _kr(backend: KeyringBackend | None) -> KeyringBackend:
    return backend if backend is not None else keyring.get_keyring()


def get_key(backend: KeyringBackend | None = None) -> str | None:
    return _kr(backend).get_password(SERVICE, KEY_NAME)


def get_or_create_key(backend: KeyringBackend | None = None) -> str:
    kr = _kr(backend)
    key = kr.get_password(SERVICE, KEY_NAME)
    if key is None:
        key = secrets.token_urlsafe(32)
        kr.set_password(SERVICE, KEY_NAME, key)
    return key


def delete_key(backend: KeyringBackend | None = None) -> None:
    try:
        _kr(backend).delete_password(SERVICE, KEY_NAME)
    except PasswordDeleteError:
        pass
