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

from typing import Literal

from .config import app_dir, get_key, load_config
from .sshkey import key_paths
from .tunnel import Backoff, TunnelGuard, TunnelState
from .wsl import Wsl

# uvicorn and the MCP server are imported only where the service really runs, so that
# the GUI (which imports this module for status/stop) stays light.

LOGGER = logging.getLogger("web_vault.container")
STATE_FILE = "container-state.json"
LAST_ERROR_FILE = "container-last-error.json"
LOG_FILE = "container.log"
STILL_ACTIVE = 259
SERVER_START_TIMEOUT = 15.0

# Why the service ended before (or instead of) running; i18n texts: container.state.<reason>.
StartError = Literal["no_config", "no_key", "windows_port_busy", "http_failed", "failed"]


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


def _error_path(path: Path | None) -> Path:
    return path if path is not None else app_dir() / LAST_ERROR_FILE


def write_last_error(reason: StartError, path: Path | None = None) -> None:
    """Record why the service could not start or ended with an error (no secrets, only an id)."""
    try:
        target = _error_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps({"reason": reason, "time": time.time()}), encoding="utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        LOGGER.error("could not write last-error file: %s", exc)


def read_last_error(path: Path | None = None) -> str | None:
    try:
        reason = json.loads(_error_path(path).read_text(encoding="utf-8"))["reason"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return reason if isinstance(reason, str) and reason else None


def clear_last_error(path: Path | None = None) -> None:
    try:
        _error_path(path).unlink(missing_ok=True)
    except OSError:
        pass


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


WSL_RELAY = "wslrelay.exe"
_LISTEN_REMOTE = ("0.0.0.0:0", "[::]:0")


def port_owner(port: int, *, runner=subprocess.run) -> str | None:
    """Image name of the process listening on the Windows port, None if unknown.

    netstat's state column is localized, so listening rows are found by their remote
    address (0.0.0.0:0)."""
    try:
        out = runner(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                     timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).stdout or ""
        pid = next((cols[-1] for cols in (ln.split() for ln in out.splitlines())
                    if len(cols) >= 5 and cols[0] == "TCP" and cols[1].endswith(f":{port}")
                    and cols[2] in _LISTEN_REMOTE), None)
        if pid is None:
            return None
        task = runner(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                      capture_output=True, text=True, timeout=10,
                      creationflags=subprocess.CREATE_NO_WINDOW).stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return None
    first = task.strip().splitlines()[0] if task.strip() else ""
    return first.split('","')[0].strip('"') if first.startswith('"') else None


def busy_in_wsl(port: int, owner=port_owner) -> bool:
    """True if the Windows port is held by WSL's localhost forwarding (wslrelay.exe),
    i.e. the port is really taken inside WSL."""
    name = owner(port)
    return name is not None and name.lower() == WSL_RELAY


def _windows_port_free(port: int) -> bool:
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    except OSError:
        return False
    return True


UVICORN_LOGGER = "uvicorn.error"


def _log_filter(record: logging.LogRecord) -> bool:
    # uvicorn.error carries bind failures (WARNING+); its INFO chatter stays out.
    return record.name != UVICORN_LOGGER or record.levelno >= logging.WARNING


def _setup_log(directory: Path) -> logging.Handler:
    directory.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        directory / LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.addFilter(_log_filter)
    LOGGER.addHandler(handler)
    LOGGER.setLevel(logging.INFO)
    logging.getLogger(UVICORN_LOGGER).addHandler(handler)
    return handler


def _default_app_factory(bearer: str, port: int):
    from web_vault.server import create_server

    from .http_app import build_app

    # Never elicitation: the client in the container could approve its own writes.
    return build_app(create_server(elicitation=False), bearer, port)


def run_service(*, config_path: Path | None = None, backend=None, wsl=None,
                guard_factory=TunnelGuard, app_factory=_default_app_factory,
                port_owner=port_owner, wait=time.sleep) -> int:
    base = app_dir()
    handler = _setup_log(base)
    try:
        return _run(base, config_path, backend, wsl, guard_factory, app_factory,
                    port_owner, wait)
    finally:
        LOGGER.removeHandler(handler)
        logging.getLogger(UVICORN_LOGGER).removeHandler(handler)
        handler.close()


def _fail(base: Path, rc: int, reason: StartError) -> int:
    write_last_error(reason, base / LAST_ERROR_FILE)
    return rc


def _run(base, config_path, backend, wsl, guard_factory, app_factory, owner, wait) -> int:
    import uvicorn

    cfg = load_config(config_path)
    if cfg is None or not cfg.distro or not cfg.wsl_user:
        LOGGER.error("no usable container settings; run the setup first")
        return _fail(base, 2, "no_config")
    bearer: str | None = get_key(backend)
    if not bearer:
        LOGGER.error("no connection key stored; run the setup first")
        return _fail(base, 2, "no_key")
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

    # A listener on 127.0.0.1:<port> inside WSL is mirrored onto the Windows port by WSL's
    # localhost forwarding (wslrelay.exe). That is "port taken in WSL": wait for it to go
    # away with growing delays instead of exiting. Anything else on the port is fatal.
    backoff = Backoff()
    waiting = False
    while not _windows_port_free(cfg.port):
        if not busy_in_wsl(cfg.port, owner):
            LOGGER.error("port %d is not free on Windows", cfg.port)
            state_file.unlink(missing_ok=True)
            return _fail(base, 3, "windows_port_busy")
        if not waiting:
            LOGGER.warning("port %d is busy in WSL (mirrored to Windows by %s); waiting",
                           cfg.port, WSL_RELAY)
            waiting = True
        on_state("port_in_use", "")
        wait(backoff.next_delay(0))

    # The guard gets the SSH identity FILE; the bearer goes only to the HTTP app.
    identity_file: Path = key_paths(base / "ssh")[0]
    guard = guard_factory(cfg, wsl if wsl is not None else Wsl(), identity_file,
                          base / "ssh" / "known_hosts", on_state=on_state)
    config = uvicorn.Config(app_factory(bearer, cfg.port), host="127.0.0.1", port=cfg.port,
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
    deadline = time.monotonic() + SERVER_START_TIMEOUT
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        LOGGER.error("http server did not start on 127.0.0.1:%d", cfg.port)
        server.should_exit = True
        thread.join(timeout=10)
        return _fail(base, 3, "http_failed")
    clear_last_error(base / LAST_ERROR_FILE)
    LOGGER.info("service started on 127.0.0.1:%d (pid %d)", cfg.port, os.getpid())
    on_state("connecting", "")  # state file exists before the first (maybe slow) wsl.exe call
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
    if rc == 0 and server_failed.is_set():
        rc = 3
    if rc == 1:
        write_last_error("failed", base / LAST_ERROR_FILE)
    elif rc == 3:
        write_last_error("http_failed", base / LAST_ERROR_FILE)
    return rc

