"""Checks, setup and removal of the container mode (logic behind the GUI assistant).

Secrets (connection key, authorized_keys content) reach WSL only via stdin,
never in a script string or argv. Messages never contain secrets.
"""
from __future__ import annotations

import re
import shlex
import shutil
import socket
import subprocess
import time
import winreg
from dataclasses import dataclass

from . import autostart, service
from .config import (ContainerConfig, app_dir, delete_config, delete_key,
                     get_or_create_key, save_config)
from web_vault.i18n import MESSAGES, detect_language, t

from .sshkey import (authorized_line, ensure_key, forget_host, key_paths, merge_authorized,
                     openssh_tool, restrict_acl, strip_authorized)
from .tunnel import HOST_KEY_ALIAS

DEVICE = "web-vault"
MCP_NAME = "web-vault"
_AK = "~/.ssh/authorized_keys"
_MAX_MSG = 200
PORT_FREE_WAIT = 5.0

# Removal treats "already gone" as success. Decided by stderr/stdout text, because both
# tools exit with 1 for "absent" and for real failures alike:
# - incus: "Device doesn't exist" (device already removed) or "Instance not found"
#   (container deleted, so its device is gone too). "Instance is not running" etc. fail.
# - claude mcp remove: "No ... MCP server found with name ..." or, in newer versions,
#   "No MCP server named ... in ... scope" (entry already absent).
#   "command not found" (claude missing) and incus errors fail.
_DEVICE_ABSENT = re.compile(r"device (doesn't|does not) exist|instance not found", re.I)
_MCP_ABSENT = re.compile(r"no\b.*\bmcp server\b.*\bfound|no mcp server named\b|instance not found",
                         re.I)


@dataclass
class Check:
    id: str
    ok: bool
    hint_key: str = ""
    hint_command: str = ""


@dataclass
class StepResult:
    """message_key is an i18n key (container.step.*); detail is cleaned raw text
    (stderr, exception, tunnel state, ...) for the {detail} placeholder, may be empty."""
    step: str
    ok: bool
    message_key: str = "container.step.ok"
    detail: str = ""


class _StepError(Exception):
    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key, self.detail = key, detail


def _hint(check_id: str, command: str = "") -> Check:
    return Check(check_id, False, f"container.hint.{check_id}", command)


def _ct(cfg_or_name) -> str:
    return shlex.quote(getattr(cfg_or_name, "container", cfg_or_name))


def _in_user(cfg: ContainerConfig, inner: str) -> str:
    return (f"incus exec {_ct(cfg)} -- su - {shlex.quote(cfg.container_user)} "
            f"-c {shlex.quote(inner)}")


def list_containers(wsl, distro: str) -> list[str]:
    res = wsl.sh(distro, "incus list status=running -c n -f csv")
    if not res.ok:
        return []
    return [ln.strip() for ln in res.out.splitlines() if ln.strip()]


def default_user(wsl, distro: str, container: str) -> str:
    res = wsl.sh(distro, f"incus exec {shlex.quote(container)} -- getent passwd 1000")
    if not res.ok or ":" not in res.out:
        return ""
    return res.out.strip().splitlines()[0].split(":")[0]


def _windows_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _wsl_port_free(out: str, port: int) -> bool:
    for ln in out.splitlines()[1:]:
        cols = ln.split()
        if len(cols) >= 4 and cols[3].endswith(f":{port}"):
            return False
    return True


def run_checks(wsl, cfg: ContainerConfig, *, which=openssh_tool,
               status=service.status, port_free=_windows_port_free,
               in_wsl=service.busy_in_wsl) -> list[Check]:
    ours = status()
    own_service = ours is not None and ours.port == cfg.port
    checks: list[Check] = []

    def add(ok: bool, check_id: str, command: str = "") -> None:
        checks.append(Check(check_id, True) if ok else _hint(check_id, command))

    add(which("ssh") is not None, "ssh_exe")
    running = cfg.distro in wsl.running()
    add(running, "distro_running")
    if running:
        sshd = any(wsl.sh(cfg.distro, f"systemctl is-active {u} 2>/dev/null").out.strip() == "active"
                   for u in ("ssh", "sshd"))
        add(sshd, "sshd",
            "sudo apt install openssh-server && sudo systemctl enable --now ssh")
        listing = wsl.sh(cfg.distro, "incus list status=running -c n -f csv")
        add(listing.ok, "incus")
        names = [ln.strip() for ln in listing.out.splitlines()] if listing.ok else []
        add(cfg.container in names, "container")
        claude = wsl.sh(cfg.distro, _in_user(cfg, "command -v claude"))
        add(claude.ok and bool(claude.out.strip()), "claude")
    else:
        for cid in ("sshd", "incus", "container", "claude"):
            add(False, cid)
    # Held by wslrelay.exe = taken inside WSL (localhost forwarding): port_wsl reports it.
    add(own_service or port_free(cfg.port) or in_wsl(cfg.port), "port_windows")
    if running:
        ss = wsl.sh(cfg.distro, "ss -ltn")
        add(own_service or (ss.ok and _wsl_port_free(ss.out, cfg.port)), "port_wsl")
    else:
        add(False, "port_wsl")
    return checks


def _clean(text: str, *secrets: str) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    text = " ".join(text.split())
    return text[:_MAX_MSG]


def _res(res, *secrets: str) -> tuple[bool, str, str]:
    if res.ok:
        return True, "container.step.ok", ""
    return False, "container.step.failed", _clean(res.err or f"exit {res.code}", *secrets)


def _start_service(port: int | None = None, *, status=service.status, popen=subprocess.Popen,
                   command=autostart.service_command, stop=service.stop_service,
                   last_error=service.read_last_error, clear_error=service.clear_last_error,
                   port_free=_windows_port_free, timeout: float = 10, sleep=time.sleep,
                   clock=time.monotonic) -> tuple[bool, str]:
    """Restart the service (so new port/distro take effect) and wait until the
    tunnel is connected. Returns (ok, last tunnel state or start-error reason)."""
    stop()
    if port is not None:  # the old process may need a moment to release the port
        free_by = clock() + PORT_FREE_WAIT
        while not port_free(port) and clock() < free_by:
            sleep(0.1)
    clear_error()
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
    popen(command(), creationflags=flags, close_fds=True,
          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = clock() + timeout
    last = "no_status"
    while True:
        st = status()
        if st is not None:
            last = str(st.tunnel)
            if last == "connected":
                return True, last
        else:
            reason = last_error()
            if reason:
                return False, reason
        if clock() >= deadline:
            return False, last
        sleep(0.25)


def _http_code(wsl, cfg: ContainerConfig, path: str) -> str:
    url = f"http://127.0.0.1:{cfg.port}{path}"
    py = ("import urllib.request as r, urllib.error as e\n"
          "try:\n print(r.urlopen(%r).status)\n"
          "except e.HTTPError as x:\n print(x.code)\n" % url)
    inner = (f"if command -v curl >/dev/null 2>&1; then "
             f"curl -s -o /dev/null -w '%{{http_code}}' {shlex.quote(url)}; "
             f"elif command -v python3 >/dev/null 2>&1; then python3 -c {shlex.quote(py)}; "
             f"else echo none; fi")
    res = wsl.sh(cfg.distro, f"incus exec {_ct(cfg)} -- sh -c {shlex.quote(inner)}")
    return res.out.strip() if res.ok else "error"


def final_probe(wsl, cfg: ContainerConfig) -> StepResult:
    ok_code = _http_code(wsl, cfg, "/ok")
    if ok_code == "none":
        return StepResult("probe", True, "container.step.probe_no_tool")
    if ok_code != "200":
        return StepResult("probe", False, "container.step.probe_ok_code", _clean(ok_code))
    mcp_code = _http_code(wsl, cfg, "/mcp")
    if mcp_code != "401":
        return StepResult("probe", False, "container.step.probe_mcp_code", _clean(mcp_code))
    return StepResult("probe", True)


def _write_authorized(wsl, distro: str, text: str):
    script = (f"mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat > {_AK}.tmp && "
              f"chmod 600 {_AK}.tmp && mv {_AK}.tmp {_AK}")
    return wsl.sh(distro, script, stdin=text)


def _read_authorized(wsl, distro: str) -> str | None:
    """File content ("" if the file does not exist); None if reading failed."""
    res = wsl.sh(distro, f"[ ! -e {_AK} ] || cat {_AK}")
    return res.out if res.ok else None


def state_text(state: str) -> str:
    """Translated tunnel state / start-error reason; unknown ids stay as they are."""
    key = f"container.state.{state}"
    return t(key) if key in MESSAGES[detect_language()] else state


def set_up(wsl, cfg: ContainerConfig, *, backend=None, runner=subprocess.run,
           reg=winreg, start=_start_service, probe=final_probe, acl=None) -> list[StepResult]:
    for name in ("distro", "container", "container_user"):
        if not getattr(cfg, name).strip():
            return [StepResult("config", False, "container.step.config_empty", name)]
    who = wsl.sh(cfg.distro, "whoami")
    wsl_user = who.out.strip() if who.ok else ""
    if not wsl_user:
        return [StepResult("wsl_user", False, "container.step.wsl_user_failed")]
    cfg = ContainerConfig(cfg.distro, cfg.container, cfg.container_user, wsl_user, cfg.port)

    results: list[StepResult] = []
    state: dict = {}

    def s_key():
        ssh_dir = app_dir() / "ssh"
        state["pub"] = ensure_key(ssh_dir, runner)
        try:
            (acl or (lambda p: restrict_acl(p, runner)))(key_paths(ssh_dir)[0])
        except (subprocess.CalledProcessError, OSError):
            return False, "container.step.key_acl_failed", ""
        # Re-running the setup is the remedy for host_key_changed: forget the old host key,
        # the tunnel learns the current one on its next connect (accept-new).
        forget_host(ssh_dir / "known_hosts", HOST_KEY_ALIAS)
        return True, "container.step.ok", ""

    def s_authorized():
        line = authorized_line(state["pub"], cfg.port)
        current = _read_authorized(wsl, cfg.distro)
        if current is None:
            return False, "container.step.authorized_read_failed", ""
        return _res(_write_authorized(wsl, cfg.distro, merge_authorized(current, line)))

    def s_conn_key():
        state["key"] = get_or_create_key(backend)
        return True, "container.step.ok", ""

    def s_proxy():
        ct = _ct(cfg)
        wsl.sh(cfg.distro, f"incus config device remove {ct} {DEVICE}")
        port = cfg.port
        res = wsl.sh(cfg.distro,
                     f"incus config device add {ct} {DEVICE} proxy "
                     f"listen=tcp:127.0.0.1:{port} connect=tcp:127.0.0.1:{port} bind=instance")
        return _res(res)

    def s_mcp():
        inner = (f"read -r k; claude mcp remove --scope user {MCP_NAME} </dev/null >/dev/null 2>&1; "
                 f"claude mcp add --transport http --scope user {MCP_NAME} "
                 f'http://127.0.0.1:{cfg.port}/mcp --header "Authorization: Bearer $k"')
        res = wsl.sh(cfg.distro, _in_user(cfg, inner), stdin=state["key"] + "\n")
        return _res(res, state["key"])

    def s_save():
        save_config(cfg)
        return True, "container.step.ok", ""

    def s_autostart():
        autostart.enable(autostart.service_command(), reg)
        return True, "container.step.ok", ""

    def s_start():
        ok, last = start(port=cfg.port)
        if ok:
            return True, "container.step.ok", ""
        return False, "container.step.start_failed", state_text(last)

    def s_probe():
        res = probe(wsl, cfg)
        return res.ok, res.message_key, res.detail

    steps = [("key", s_key), ("authorized_keys", s_authorized),
             ("connection_key", s_conn_key), ("proxy_device", s_proxy),
             ("mcp_add", s_mcp), ("save_config", s_save),
             ("autostart", s_autostart), ("start", s_start), ("probe", s_probe)]
    for name, fn in steps:
        try:
            ok, key, detail = fn()
        except Exception as exc:  # noqa: BLE001 - every failure becomes a step result
            ok, key = False, "container.step.failed"
            detail = _clean(f"{type(exc).__name__}: {exc}", state.get("key", ""))
        results.append(StepResult(name, ok, key, detail))
        if not ok:
            break
    return results


def remove(wsl, cfg: ContainerConfig, *, backend=None, reg=winreg,
           stop=service.stop_service) -> list[StepResult]:
    results: list[StepResult] = []

    def run(name: str, fn, needs_wsl: bool = False) -> None:
        if needs_wsl and cfg.distro not in wsl.running():
            results.append(StepResult(name, True, "container.step.skipped_wsl_stopped"))
            return
        try:
            fn()
            results.append(StepResult(name, True))
        except _StepError as exc:
            results.append(StepResult(name, False, exc.key, exc.detail))
        except Exception as exc:  # noqa: BLE001
            results.append(StepResult(name, False, "container.step.failed",
                                      _clean(f"{type(exc).__name__}: {exc}")))

    def check(res, absent: re.Pattern) -> None:
        if not res.ok and not absent.search(f"{res.err}\n{res.out}"):
            raise _StepError("container.step.failed",
                             _clean(res.err or res.out or f"exit {res.code}"))

    def proxy():
        check(wsl.sh(cfg.distro, f"incus config device remove {_ct(cfg)} {DEVICE}"),
              _DEVICE_ABSENT)

    def mcp():
        check(wsl.sh(cfg.distro, _in_user(
            cfg, f"claude mcp remove --scope user {MCP_NAME} </dev/null 2>&1")), _MCP_ABSENT)

    def authorized():
        text = _read_authorized(wsl, cfg.distro)
        if text is None:
            raise _StepError("container.step.authorized_read_failed")
        if text:
            res = _write_authorized(wsl, cfg.distro, strip_authorized(text))
            if not res.ok:
                raise _StepError("container.step.failed", _clean(res.err or f"exit {res.code}"))

    run("stop_service", stop)
    run("autostart", lambda: autostart.disable(reg))
    run("proxy_device", proxy, True)
    run("mcp_remove", mcp, True)
    run("authorized_keys", authorized, True)
    run("ssh_files", lambda: shutil.rmtree(app_dir() / "ssh", ignore_errors=True))
    run("connection_key", lambda: delete_key(backend))
    run("config", lambda: (delete_config(), service.clear_last_error()))
    return results
