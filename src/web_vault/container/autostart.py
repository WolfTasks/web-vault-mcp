"""Autostart of the container service via HKCU Run (no admin rights needed)."""
from __future__ import annotations

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "web-vault-container"


def service_command() -> str:
    exe = Path(sys.prefix) / "pythonw.exe"
    if not exe.exists() and (Path(sys.prefix) / "Scripts" / "pythonw.exe").exists():
        exe = Path(sys.prefix) / "Scripts" / "pythonw.exe"  # venv layout
    return f'"{exe}" -m web_vault container run'


def enable(command: str, reg=winreg) -> None:
    with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as key:
        reg.SetValueEx(key, VALUE_NAME, 0, reg.REG_SZ, command)


def disable(reg=winreg) -> None:
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as key:
            reg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass


def is_enabled(reg=winreg) -> bool:
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ) as key:
            reg.QueryValueEx(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return False
