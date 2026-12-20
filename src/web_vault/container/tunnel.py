"""Reverse-SSH tunnel guard: keeps ssh.exe running from Windows into WSL."""
from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from .config import ContainerConfig
from .sshkey import openssh_tool

TunnelState = Literal["connecting", "connected", "wsl_stopped", "refused", "port_in_use",
                      "key_rejected", "key_permissions", "host_key_changed", "stopped"]

HOST_KEY_ALIAS = "web-vault-wsl"
DETAIL_MAX = 2000
CONNECT_GRACE = 2.0
POLL_INTERVAL = 0.5
WSL_WAIT = 5.0


def ssh_command(cfg: ContainerConfig, ip: str, identity_file: Path,
                known_hosts: Path, *, exe: str = "ssh.exe") -> list[str]:
    fwd = f"127.0.0.1:{cfg.port}:127.0.0.1:{cfg.port}"
    # OpenSSH splits -o values on whitespace: use forward slashes so no backslash is read as
    # an escape, and quote the path only if it has a space (profile paths may). Quotes only
    # when needed: Git's ssh.exe (MSYS) rejects the escaped quotes as "invalid quotes".
    kh = Path(known_hosts).as_posix()
    if any(c.isspace() for c in kh):
        kh = f'"{kh}"'
    opts = ["IdentitiesOnly=yes", "BatchMode=yes", "ExitOnForwardFailure=yes",
            "ServerAliveInterval=15", "ServerAliveCountMax=3",
            "StrictHostKeyChecking=accept-new",
            f"UserKnownHostsFile={kh}",
            f"HostKeyAlias={HOST_KEY_ALIAS}"]
    cmd = [exe, "-N", "-T", "-R", fwd, "-i", str(identity_file)]
    for o in opts:
        cmd += ["-o", o]
    return cmd + [f"{cfg.wsl_user}@{ip}"]


def classify(stderr: str) -> TunnelState:
    s = stderr.lower()
    if "host identification has changed" in s:
        return "host_key_changed"
    if "remote port forwarding failed" in s:
        return "port_in_use"
    if "unprotected private key file" in s or "bad permissions" in s:
        return "key_permissions"
    if "permission denied" in s:
        return "key_rejected"
    return "refused"


class Backoff:
    def __init__(self, start: float = 2.0, cap: float = 60.0, reset_after: float = 60.0):
        self._start, self._cap, self._reset = start, cap, reset_after
        self._next = start

    def next_delay(self, connected_for: float) -> float:
        if connected_for > self._reset:
            self._next = self._start
        delay = self._next
        self._next = min(self._next * 2, self._cap)
        return delay


class TunnelGuard:
    def __init__(self, cfg: ContainerConfig, wsl, identity_file: Path, known_hosts: Path, *,
                 popen=subprocess.Popen, sleep: Callable[[float], None] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 on_state: Callable[[TunnelState, str], None]):
        # A str here would be a secret mixed up with a path (the bearer key once was):
        # refuse it before it can reach the ssh.exe command line.
        if not isinstance(identity_file, Path) or not isinstance(known_hosts, Path):
            raise TypeError("identity_file and known_hosts must be Path objects")
        self._cfg, self._wsl, self._key, self._kh = cfg, wsl, identity_file, known_hosts
        self._popen, self._clock, self._on_state = popen, clock, on_state
        self._stop = threading.Event()
        self._sleep = sleep if sleep is not None else self._stop.wait
        self._proc = None
        self._lock = threading.Lock()
        self._backoff = Backoff()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass

    def run(self) -> None:
        try:
            while not self._stop.is_set():
                delay = self._attempt()
                if self._stop.is_set():
                    break
                self._sleep(delay)
        finally:
            self._on_state("stopped", "")

    def _attempt(self) -> float:
        cfg = self._cfg
        if cfg.distro not in self._wsl.running():
            self._on_state("wsl_stopped", "")
            return WSL_WAIT
        res = self._wsl.sh(cfg.distro, "hostname -I", timeout=15)
        tokens = res.out.split() if res.ok else []
        if not tokens:
            self._on_state("refused", _short(res.err))
            return self._backoff.next_delay(0)
        self._on_state("connecting", "")
        cmd = ssh_command(cfg, tokens[0], self._key, self._kh,
                          exe=openssh_tool("ssh") or "ssh.exe")
        try:
            proc = self._popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self._on_state("refused", _short(str(exc)))
            return self._backoff.next_delay(0)
        with self._lock:
            self._proc = proc
        if self._stop.is_set():
            proc.terminate()
        chunks: list[str] = []
        reader = threading.Thread(target=_drain, args=(proc.stderr, chunks), daemon=True)
        reader.start()
        connected_at = None
        try:
            start = self._clock()
            while proc.poll() is None and not self._stop.is_set():
                if connected_at is None and self._clock() - start >= CONNECT_GRACE:
                    connected_at = self._clock()
                    self._on_state("connected", "")
                self._sleep(POLL_INTERVAL)
        finally:
            try:
                if proc.poll() is None:
                    _terminate(proc)
            finally:
                with self._lock:
                    self._proc = None
        reader.join(timeout=2)
        if self._stop.is_set():
            return 0
        detail = _short("".join(chunks))
        self._on_state(classify(detail), detail)
        connected_for = self._clock() - connected_at if connected_at is not None else 0.0
        return self._backoff.next_delay(connected_for)


def _short(text: str) -> str:
    return text.strip()[-DETAIL_MAX:]


def _drain(stream, chunks: list[str]) -> None:
    try:
        for line in iter(stream.readline, b""):
            chunks.append(line.decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        pass


def _terminate(proc) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
