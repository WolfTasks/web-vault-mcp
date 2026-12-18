"""Thin wrapper around wsl.exe (no console window, secrets only via stdin)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def _decode_list(data: bytes) -> list[str]:
    text = data.decode("utf-16-le" if b"\0" in data else "utf-8", errors="replace")
    return [ln.strip().lstrip("\ufeff") for ln in text.splitlines() if ln.strip()]


class Wsl:
    def __init__(self, runner=subprocess.run, exe: str = "wsl.exe"):
        self._run = runner
        self._exe = exe

    def _call(self, args: list[str], *, input: bytes | None = None, timeout: float = 30):
        return self._run(
            [self._exe, *args],
            input=input,
            capture_output=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def _list(self, args: list[str]) -> list[str]:
        try:
            proc = self._call(args, timeout=15)
        except (subprocess.TimeoutExpired, OSError):
            return []
        return _decode_list(proc.stdout or b"") if proc.returncode == 0 else []

    def distros(self) -> list[str]:
        return self._list(["-l", "-q"])

    def running(self) -> list[str]:
        return self._list(["-l", "--running", "-q"])

    def sh(self, distro: str, script: str, *, stdin: str | None = None,
           timeout: float = 30) -> Result:
        data = stdin.encode("utf-8") if stdin is not None else None
        try:
            proc = self._call(["-d", distro, "--exec", "sh", "-c", script],
                              input=data, timeout=timeout)
        except subprocess.TimeoutExpired:
            return Result(124, "", "timeout")
        except OSError:
            return Result(127, "", "wsl.exe not found")
        return Result(proc.returncode,
                      (proc.stdout or b"").decode("utf-8", errors="replace"),
                      (proc.stderr or b"").decode("utf-8", errors="replace"))
