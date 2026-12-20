import socket
import time
from pathlib import Path

import pytest
from starlette.applications import Starlette

from web_vault.container import service
from web_vault.container.config import ContainerConfig, get_or_create_key, save_config
from web_vault.container.service import ServiceState


@pytest.fixture
def appdir(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "web-vault-mcp"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_cfg(appdir, port):
    path = appdir / "container.json"
    save_config(ContainerConfig("Ubuntu", "box", "dev", "wsluser", port), path)
    return path


def log_text(appdir) -> str:
    for h in list(service.LOGGER.handlers):
        h.flush()
    return (appdir / "container.log").read_text(encoding="utf-8")


def test_state_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    st = ServiceState(pid=42, tunnel="connected", detail="x", port=8765, updated=1.5)
    service.write_state(st, p)
    assert service.read_state(p) == st


def test_read_state_garbage(tmp_path):
    p = tmp_path / "s.json"
    assert service.read_state(p) is None
    p.write_text("{nope", encoding="utf-8")
    assert service.read_state(p) is None


def _st(started=100.0):
    return ServiceState(42, "connected", "", 8765, 1.0, started)


def test_status_none_when_pid_dead(tmp_path):
    p = tmp_path / "s.json"
    service.write_state(_st(), p)
    assert service.status(p, started_of=lambda pid: None) is None
    assert service.status(p, started_of=lambda pid: 100.0).pid == 42


def test_status_none_when_pid_reused(tmp_path):
    p = tmp_path / "s.json"
    service.write_state(_st(), p)
    assert service.status(p, started_of=lambda pid: 5000.0) is None


def test_status_none_for_state_without_started(tmp_path):
    p = tmp_path / "s.json"
    service.write_state(_st(0.0), p)
    assert service.status(p, started_of=lambda pid: 0.0) is None


def test_proc_started_real():
    import os
    t = service._proc_started(os.getpid())
    assert t and t > 0
    assert service._proc_started(0x7FFFFFF0) is None


def test_run_without_config_exits_2(appdir, fake_keyring):
    assert service.run_service(config_path=appdir / "none.json", backend=fake_keyring) == 2
    assert "container.json" in log_text(appdir) or log_text(appdir).strip()


def test_run_with_empty_distro_exits_2(appdir, fake_keyring):
    path = appdir / "container.json"
    save_config(ContainerConfig("", "box", "dev", "wsluser", 8765), path)
    assert service.run_service(config_path=path, backend=fake_keyring) == 2


def test_run_without_key_exits_2(appdir, fake_keyring):
    path = make_cfg(appdir, free_port())
    assert service.run_service(config_path=path, backend=fake_keyring) == 2


def test_run_port_busy_exits_3(appdir, fake_keyring):
    key = get_or_create_key(fake_keyring)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        path = make_cfg(appdir, s.getsockname()[1])
        assert service.run_service(config_path=path, backend=fake_keyring) == 3
    text = log_text(appdir)
    assert text.strip()
    assert key not in text


def test_stop_calls_taskkill_tree(tmp_path):
    p = tmp_path / "s.json"
    service.write_state(ServiceState(4711, "connected", "", 8765, 1.0, 100.0), p)
    calls = []
    assert service.stop_service(p, kill=calls.append, started_of=lambda pid: 100.0) is True
    assert calls[0][0].lower().startswith("taskkill")
    assert "/PID" in calls[0] and "4711" in calls[0] and "/T" in calls[0] and "/F" in calls[0]
    assert not p.exists()


def test_stop_without_state_or_dead_pid(tmp_path):
    p = tmp_path / "s.json"
    calls = []
    assert service.stop_service(p, kill=calls.append) is False
    service.write_state(_st(), p)
    assert service.stop_service(p, kill=calls.append, started_of=lambda pid: None) is False
    assert calls == [] and not p.exists()


def test_stop_does_not_kill_reused_pid(tmp_path):
    p = tmp_path / "s.json"
    service.write_state(_st(), p)
    calls = []
    assert service.stop_service(p, kill=calls.append, started_of=lambda pid: 9999.0) is False
    assert calls == [] and not p.exists()


def test_run_records_own_start_time(appdir, fake_keyring):
    import os
    get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())
    seen = []

    class Guard(FakeGuard):
        def run(self):
            self.on_state("connected", "")
            seen.append(service.read_state(appdir / "container-state.json"))

    service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                        guard_factory=Guard, app_factory=lambda k, p: Starlette())
    assert seen[0].pid == os.getpid()
    assert seen[0].started == service._proc_started(os.getpid())


class FakeGuard:
    check_state = True

    def __init__(self, cfg, wsl, key, known_hosts, *, on_state, **kw):
        self.on_state, self.states = on_state, []
        self.key, self.known_hosts = key, known_hosts
        FakeGuard.last = self

    def run(self):
        self.on_state("connecting", "")
        self.on_state("connected", "")
        time.sleep(0.5)
        if self.check_state:
            assert (Path(self.known_hosts).parent.parent / "container-state.json").exists()
        self.on_state("stopped", "")

    def stop(self):
        pass


def test_log_has_no_key_and_state_removed(appdir, fake_keyring):
    key = get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())
    rc = service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                             guard_factory=FakeGuard, app_factory=lambda k, p: Starlette())
    assert rc == 0
    assert key not in log_text(appdir)
    assert not (appdir / "container-state.json").exists()
    assert FakeGuard.last.known_hosts == appdir / "ssh" / "known_hosts"


class RaisingGuard(FakeGuard):
    def run(self):
        raise RuntimeError("boom")


def test_guard_exception_cleans_up(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    port = free_port()
    path = make_cfg(appdir, port)
    rc = service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                             guard_factory=RaisingGuard, app_factory=lambda k, p: Starlette())
    assert rc != 0
    assert not (appdir / "container-state.json").exists()
    with socket.socket() as s:  # uvicorn is gone, port is free again
        s.bind(("127.0.0.1", port))


def test_state_write_failure_is_logged(appdir, fake_keyring, monkeypatch):
    get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())

    def bad(*a, **k):
        raise OSError("disk full")

    class Guard(FakeGuard):
        check_state = False

    monkeypatch.setattr(service, "write_state", bad)
    rc = service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                             guard_factory=Guard, app_factory=lambda k, p: Starlette())
    assert rc == 0
    assert "disk full" in log_text(appdir)


# --- C1: the guard gets the SSH identity file, never the bearer -----------------------

def test_guard_receives_identity_file_not_bearer(appdir, fake_keyring):
    bearer = get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())
    seen = []
    service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                        guard_factory=FakeGuard,
                        app_factory=lambda k, p: seen.append(k) or Starlette())
    assert FakeGuard.last.key == appdir / "ssh" / "id_ed25519"
    assert isinstance(FakeGuard.last.key, Path)
    assert seen == [bearer]


def test_wiring_real_guard_bearer_never_in_argv_state_or_log(appdir, fake_keyring):
    import io

    from tests.container.fakes import FakeWsl
    from web_vault.container.tunnel import TunnelGuard
    from web_vault.container.wsl import Result

    bearer = get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())
    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add(r"hostname -I", Result(0, "172.20.1.2 172.17.0.1\n", ""))
    argvs, states, holder = [], [], {}

    class Proc:
        def __init__(self):
            self.stderr = io.BytesIO(b"user@172.20.1.2: Permission denied (publickey).\n")

        def poll(self):
            return 255

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 255

    def popen(cmd, **kw):
        argvs.append(list(cmd))
        return Proc()

    def sleep(_d):
        states.append(service.read_state(appdir / "container-state.json"))
        holder["g"].stop()

    def factory(*a, **kw):
        g = TunnelGuard(*a, popen=popen, sleep=sleep, **kw)
        holder["g"] = g
        return g

    rc = service.run_service(config_path=path, backend=fake_keyring, wsl=wsl,
                             guard_factory=factory, app_factory=lambda k, p: Starlette())
    assert rc == 0
    assert argvs, "ssh was never started"
    for argv in argvs:
        assert all(bearer not in a for a in argv)
        assert argv[argv.index("-i") + 1] == str(appdir / "ssh" / "id_ed25519")
    assert states and states[0].tunnel == "key_rejected"
    assert all(bearer not in st.detail for st in states)
    assert bearer not in log_text(appdir)


# --- I1: start failures leave a last-error record -------------------------------------

def test_no_config_writes_last_error(appdir, fake_keyring):
    service.run_service(config_path=appdir / "none.json", backend=fake_keyring)
    assert service.read_last_error(appdir / "container-last-error.json") == "no_config"


def test_no_key_writes_last_error(appdir, fake_keyring):
    service.run_service(config_path=make_cfg(appdir, free_port()), backend=fake_keyring)
    assert service.read_last_error(appdir / "container-last-error.json") == "no_key"


def test_port_busy_writes_last_error(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        service.run_service(config_path=make_cfg(appdir, s.getsockname()[1]), backend=fake_keyring)
    assert service.read_last_error(appdir / "container-last-error.json") == "windows_port_busy"


def test_successful_start_clears_last_error(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    service.write_last_error("no_key", appdir / "container-last-error.json")
    rc = service.run_service(config_path=make_cfg(appdir, free_port()), backend=fake_keyring,
                             wsl=object(), guard_factory=FakeGuard,
                             app_factory=lambda k, p: Starlette())
    assert rc == 0
    assert service.read_last_error(appdir / "container-last-error.json") is None


def test_guard_crash_writes_last_error(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    service.run_service(config_path=make_cfg(appdir, free_port()), backend=fake_keyring,
                        wsl=object(), guard_factory=RaisingGuard,
                        app_factory=lambda k, p: Starlette())
    assert service.read_last_error(appdir / "container-last-error.json") == "failed"


def test_http_bind_failure_logged_and_recorded(appdir, fake_keyring, monkeypatch):
    """uvicorn fails to bind although the probe passed (race): reason reaches log + record."""
    get_or_create_key(fake_keyring)
    port = free_port()
    path = make_cfg(appdir, port)
    blocker = socket.socket()
    real_probe = socket.socket

    class Probe:
        """The Windows-port probe succeeds; afterwards the port gets taken."""
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            blocker.bind(("127.0.0.1", port))
            blocker.listen()
            monkeypatch.setattr(service.socket, "socket", real_probe)

        def bind(self, addr):
            pass

    monkeypatch.setattr(service.socket, "socket", Probe)
    started = []

    class Guard(FakeGuard):
        def run(self):
            started.append(1)

    try:
        rc = service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                                 guard_factory=Guard, app_factory=lambda k, p: Starlette())
    finally:
        blocker.close()
    assert rc == 3 and not started
    assert service.read_last_error(appdir / "container-last-error.json") == "http_failed"
    text = log_text(appdir)
    assert "ERROR" in text and str(port) in text


def test_last_error_roundtrip_and_garbage(tmp_path):
    p = tmp_path / "e.json"
    assert service.read_last_error(p) is None
    service.write_last_error("no_key", p)
    assert service.read_last_error(p) == "no_key"
    p.write_text("{x", encoding="utf-8")
    assert service.read_last_error(p) is None
    service.clear_last_error(p)
    assert not p.exists()


# --- F1: a state file exists before the guard's first callback --------------------------

def test_initial_connecting_state_before_guard_runs(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    path = make_cfg(appdir, free_port())
    seen = []

    class Guard(FakeGuard):
        def run(self):
            seen.append(service.read_state(appdir / "container-state.json"))

    service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                        guard_factory=Guard, app_factory=lambda k, p: Starlette())
    assert seen[0] is not None and seen[0].tunnel == "connecting"


def test_service_module_does_not_import_uvicorn():
    import subprocess
    import sys
    code = ("import sys, web_vault.gui; "
            "bad=[m for m in ('uvicorn','mcp.server','starlette') if m in sys.modules]; "
            "print(bad); sys.exit(1 if bad else 0)")
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr


NETSTAT = """
Aktive Verbindungen

  Proto  Lokale Adresse         Remoteadresse          Status           PID
  TCP    0.0.0.0:135            0.0.0.0:0              ABHÖREN         1920
  TCP    127.0.0.1:8765         0.0.0.0:0              ABHÖREN         23972
  TCP    127.0.0.1:50001        127.0.0.1:8765         HERGESTELLT     777
"""


def fake_runner(outputs: dict):
    import subprocess

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, outputs[cmd[0]], "")
    return run


def test_port_owner_from_localized_netstat():
    run = fake_runner({"netstat": NETSTAT, "tasklist": '"wslrelay.exe","23972","Console","1","4.000 K"\n'})
    assert service.port_owner(8765, runner=run) == "wslrelay.exe"


def test_port_owner_unknown():
    run = fake_runner({"netstat": NETSTAT, "tasklist": "INFORMATION: Keine Tasks.\n"})
    assert service.port_owner(8765, runner=run) is None
    assert service.port_owner(9999, runner=fake_runner({"netstat": NETSTAT})) is None


def test_port_busy_in_wsl_waits_then_starts(appdir, fake_keyring):
    """WSL's localhost forwarding (wslrelay.exe) mirrors a WSL listener onto the Windows
    port: the service reports port_in_use and waits instead of exiting."""
    get_or_create_key(fake_keyring)
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    port = blocker.getsockname()[1]
    path = make_cfg(appdir, port)
    waits, seen = [], []

    def sleep(seconds):
        seen.append(service.read_state(appdir / "container-state.json"))
        waits.append(seconds)
        if len(waits) == 3:
            blocker.close()

    rc = service.run_service(config_path=path, backend=fake_keyring, wsl=object(),
                             guard_factory=FakeGuard, app_factory=lambda k, p: Starlette(),
                             port_owner=lambda p: "wslrelay.exe", wait=sleep)
    assert rc == 0
    assert waits == sorted(waits) and waits[0] < waits[-1]
    assert all(s is not None and s.tunnel == "port_in_use" for s in seen)
    assert log_text(appdir).count("busy in WSL") == 1
    assert service.read_last_error(appdir / "container-last-error.json") is None


def test_port_busy_by_other_program_exits_3(appdir, fake_keyring):
    get_or_create_key(fake_keyring)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        path = make_cfg(appdir, s.getsockname()[1])
        rc = service.run_service(config_path=path, backend=fake_keyring,
                                 port_owner=lambda p: "java.exe", wait=lambda s: None)
    assert rc == 3
    assert service.read_last_error(appdir / "container-last-error.json") == "windows_port_busy"


def test_container_server_never_uses_elicitation(monkeypatch):
    import web_vault.server as server_mod
    seen = {}

    def fake_create_server(*args, **kwargs):
        seen.update(kwargs)
        return server_mod.create_server(*args, **kwargs)

    monkeypatch.setattr(server_mod, "create_server", fake_create_server)
    monkeypatch.setattr(server_mod, "SiteStore", lambda: None, raising=False)
    try:
        service._default_app_factory("k" * 20, 8765)
    except Exception:  # noqa: BLE001 - only the arguments matter here
        pass
    assert seen.get("elicitation") is False
