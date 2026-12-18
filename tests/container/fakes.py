"""Test doubles for the container package."""
from __future__ import annotations

import re

from web_vault.container.wsl import Result


class FakeWsl:
    """Drop-in for Wsl. rules: list of (regex, Result); first match wins.

    calls records (distro, script, stdin) for every sh() call.
    """

    def __init__(self, rules=None, default: Result | None = None,
                 running=None, distros=None):
        self.rules = list(rules or [])
        self.default = default if default is not None else Result(0, "", "")
        self.running_list = list(running or [])
        self.distros_list = list(distros or [])
        self.calls: list[tuple[str, str, str | None]] = []

    def add(self, pattern: str, result: Result) -> None:
        self.rules.append((pattern, result))

    def distros(self) -> list[str]:
        return list(self.distros_list)

    def running(self) -> list[str]:
        return list(self.running_list)

    def sh(self, distro, script, *, stdin=None, timeout=30) -> Result:
        self.calls.append((distro, script, stdin))
        for pattern, result in self.rules:
            if re.search(pattern, script):
                return result
        return self.default
