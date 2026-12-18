"""Background service for the container mode: HTTP server + tunnel guard."""
from __future__ import annotations

import ctypes
import json
import logging
import logging.handlers
import os
import socket
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import uvicorn

from .config import app_dir, get_key, load_config
from .http_app import build_app
from .tunnel import TunnelGuard, TunnelState
from .wsl import Wsl

LOGGER = logging.getLogger("web_vault.container")
STATE_FILE = "container-state.json"
LOG_FILE = "container.log"
STILL_ACTIVE = 259


@dataclass
class ServiceState:
    pid: int
    tunnel: TunnelState
    detail: str
    port: int
    updated: float
    started: float = 0.0  # creation time of the service process


def _state_path(path: Path | None) -> Path:
    return path if path is not None else app_dir() / STATE_FILE


def write_state(state: ServiceState, path: Path | None = None) -> None:
    target = _state_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(asdict(state)), encoding="utf-8")
    os.replace(tmp, target)


def read_state(path: Path | None = None) -> ServiceState | None:
    try:
        d = json.loads(_state_path(path).read_text(encoding="utf-8"))
        return ServiceState(pid=int(d["pid"]), tunnel=d["tunnel"], detail=str(d["detail"]),
                            port=int(d["port"]), updated=float(d["updated"]),
                            started=float(d.get("started", 0.0)))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _proc_started(pid: int) -> float | None:
    """Creation time (seconds since 1601) of a live process, else None."""
    if pid <= 0:
        return None
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    h = ctypes.c_void_p(handle)
    try:
        code = ctypes.c_ulong()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != STILL_ACTIVE:
            return None
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in times)):
            return None
        return times[0].value / 10_000_000
    finally:
        k32.CloseHandle(h)


def _is_our_service(state: ServiceState, started_of) -> bool:
    """True only if the pid is alive AND is the same process that wrote the state
    (guards against pid reuse after a crash or reboot left a stale file)."""
    if not state.started:
        return False
    current = started_of(state.pid)
    return current is not None and abs(current - state.started) < 0.001


def status(path: Path | None = None, *, started_of=_proc_started) -> ServiceState | None:
    state = read_state(path)
    return state if state is not None and _is_our_service(state, started_of) else None


def _taskkill(cmd: list[str]) -> None:
    subprocess.run(cmd, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=False)


def stop_service(path: Path | None = None, kill=_taskkill, *, started_of=_proc_started) -> bool:
    state = read_state(path)
    if state is None:
        return False
    running = _is_our_service(state, started_of)
    if running:
        kill(["taskkill", "/PID", str(state.pid), "/T", "/F"])
    _state_path(path).unlink(missing_ok=True)
    return running


def _setup_log(directory: Path) -> logging.Handler:
    directory.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        directory / LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    return handler


def _default_app_factory(key: str, port: int):
    from web_vault.server import create_server

    return build_app(create_server(), key, port)


def run_service(*, config_path: Path | None = None, backend=None, wsl=None,
                guard_factory=TunnelGuard, app_factory=_default_app_factory) -> int:
    base = app_dir()
    handler = _setup_log(base)
    try:
        return _run(base, config_path, backend, wsl, guard_factory, app_factory)
    finally:
        LOGGER.removeHandler(handler)
        handler.close()


def _run(base, config_path, backend, wsl, guard_factory, app_factory) -> int:
    cfg = load_config(config_path)
    if cfg is None or not cfg.distro or not cfg.wsl_user:
        LOGGER.error("no usable container settings; run the setup first")
        return 2
    key = get_key(backend)
    if not key:
        LOGGER.error("no connection key stored; run the setup first")
        return 2
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", cfg.port))
    except OSError as exc:
        LOGGER.error("port %d is not free on Windows: %s", cfg.port, exc)
        return 3

    state_file = base / STATE_FILE
    last: list[tuple[str, str]] = []
    started = _proc_started(os.getpid()) or 0.0

    def on_state(tunnel: TunnelState, detail: str) -> None:
        if not last or last[-1] != (tunnel, detail):
            last[:] = [(tunnel, detail)]
            LOGGER.info("tunnel %s %s", tunnel, detail)
        try:
            write_state(ServiceState(os.getpid(), tunnel, detail, cfg.port, time.time(), started),
                        state_file)
        except Exception as exc:  # noqa: BLE001 - never let a state write kill the tunnel
            LOGGER.error("could not write state file: %s", exc)

    guard = guard_factory(cfg, wsl if wsl is not None else Wsl(), key,
                          base / "ssh" / "known_hosts", on_state=on_state)
    config = uvicorn.Config(app_factory(key, cfg.port), host="127.0.0.1", port=cfg.port,
                            log_config=None)
    server = uvicorn.Server(config)
    server_failed = threading.Event()

    def serve() -> None:
        try:
            server.run()
        except BaseException as exc:  # noqa: BLE001 - uvicorn exits via SystemExit on bind errors
            LOGGER.error("http server failed: %s", exc)
        if not server.should_exit:  # stopped by itself, not by us
            server_failed.set()
            guard.stop()

    thread = threading.Thread(target=serve, name="web-vault-http", daemon=True)
    thread.start()
    LOGGER.info("service started on 127.0.0.1:%d (pid %d)", cfg.port, os.getpid())
    rc = 0
    try:
        guard.run()
    except KeyboardInterrupt:
        guard.stop()
    except Exception as exc:  # noqa: BLE001
        LOGGER.error("tunnel guard failed: %s", exc)
        rc = 1
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        state_file.unlink(missing_ok=True)
        LOGGER.info("service stopped")
    return 3 if server_failed.is_set() and rc == 0 else rc

