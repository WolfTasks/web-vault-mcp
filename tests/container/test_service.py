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
