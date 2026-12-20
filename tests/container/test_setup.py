from pathlib import Path

import pytest

from web_vault import i18n
from web_vault.container import service, setup
from web_vault.container.config import ContainerConfig, get_key, load_config
from web_vault.container.service import ServiceState
from web_vault.container.setup import Check, StepResult
from web_vault.container.wsl import Result

from .fakes import FakeWsl
from .test_autostart import FakeWinreg

CFG = ContainerConfig("Ubuntu", "dev-ct", "user1000", "ignored", 8765)
PUB = "ssh-ed25519 AAAATESTKEY web-vault"


@pytest.fixture(autouse=True)
def local_appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


class FsWsl(FakeWsl):
    """FakeWsl with an in-memory authorized_keys file."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.ak = ""
        self.fail_read = False

    def sh(self, distro, script, *, stdin=None, timeout=30):
        if script.startswith("[ ! -e ~/.ssh/authorized_keys ]"):
            if self.fail_read:
                return Result(124, "", "timeout")
            self.calls.append((distro, script, stdin))
            return Result(0, self.ak, "")
        if "cat > ~/.ssh/authorized_keys.tmp" in script:
            self.calls.append((distro, script, stdin))
            self.ak = stdin
            return Result(0, "", "")
        return super().sh(distro, script, stdin=stdin, timeout=timeout)


def healthy_wsl(cls=FakeWsl):
    w = cls(running=["Ubuntu"], distros=["Ubuntu"])
    w.add(r"^whoami$", Result(0, "wolf\n", ""))
    w.add(r"^systemctl is-active", Result(0, "active\n", ""))
    w.add(r"^incus list", Result(0, "dev-ct\nother\n", ""))
    w.add(r"command -v claude", Result(0, "/usr/bin/claude\n", ""))
    w.add(r"^ss -ltn", Result(0, "State Recv-Q Send-Q Local Peer\nLISTEN 0 128 0.0.0.0:22 0.0.0.0:*\n", ""))
    return w


def checks(wsl, **kw):
    kw.setdefault("which", lambda n: "ssh.exe")
    kw.setdefault("status", lambda: None)
    kw.setdefault("port_free", lambda p: True)
    kw.setdefault("in_wsl", lambda p: False)
    return setup.run_checks(wsl, CFG, **kw)


def test_checks_all_ok():
    res = checks(healthy_wsl())
    assert [c.id for c in res] == ["ssh_exe", "distro_running", "sshd", "incus",
                                   "container", "claude", "port_windows", "port_wsl"]
    assert all(c.ok for c in res)


def test_checks_sshd_missing_gives_hint():
    w = healthy_wsl()
    w.rules.insert(0, (r"^systemctl is-active", Result(3, "inactive\n", "")))
    sshd = [c for c in checks(w) if c.id == "sshd"][0]
    assert sshd == Check("sshd", False, "container.hint.sshd",
                         "sudo apt install openssh-server && sudo systemctl enable --now ssh")


def test_checks_wsl_stopped():
    w = healthy_wsl()
    w.running_list = []
    res = {c.id: c for c in checks(w)}
    assert not res["distro_running"].ok and not res["sshd"].ok and not res["port_wsl"].ok
    assert res["distro_running"].hint_key == "container.hint.distro_running"


def test_checks_ports_busy_and_own_service():
    w = healthy_wsl()
    w.rules.insert(0, (r"^ss -ltn", Result(0, "h\nLISTEN 0 1 127.0.0.1:8765 0.0.0.0:*\n", "")))
    res = {c.id: c.ok for c in checks(w, port_free=lambda p: False)}
    assert res["port_windows"] is False and res["port_wsl"] is False
    own = ServiceState(1, "connected", "", 8765, 0.0)
    res = {c.id: c.ok for c in checks(w, port_free=lambda p: False, status=lambda: own)}
    assert res["port_windows"] and res["port_wsl"]


def test_checks_port_mirrored_from_wsl_is_a_wsl_problem():
    # WSL's localhost forwarding (wslrelay.exe) holds the Windows port for a WSL listener.
    w = healthy_wsl()
    w.rules.insert(0, (r"^ss -ltn", Result(0, "h\nLISTEN 0 1 127.0.0.1:8765 0.0.0.0:*\n", "")))
    res = {c.id: c.ok for c in checks(w, port_free=lambda p: False, in_wsl=lambda p: True)}
    assert res["port_windows"] is True and res["port_wsl"] is False


def test_list_containers_and_default_user():
    w = healthy_wsl()
    w.add(r"getent passwd 1000", Result(0, "user1000:x:1000:1000::/home/user1000:/bin/bash\n", ""))
    assert setup.list_containers(w, "Ubuntu") == ["dev-ct", "other"]
    assert setup.default_user(w, "Ubuntu", "dev-ct") == "user1000"
    assert "incus exec dev-ct -- getent passwd 1000" in w.calls[-1][1]


def fake_runner(cmd, **kw):
    priv = Path(cmd[cmd.index("-f") + 1])
    priv.write_text("PRIVATE", encoding="utf-8")
    priv.with_name(priv.name + ".pub").write_text(PUB + "\n", encoding="utf-8")


def run_setup(w, fake_keyring, reg=None, **kw):
    kw.setdefault("runner", fake_runner)
    kw.setdefault("start", lambda **k: (True, "connected"))
    kw.setdefault("acl", lambda p: None)
    kw.setdefault("probe", lambda wsl, cfg: StepResult("probe", True, "ok"))
    return setup.set_up(w, CFG, backend=fake_keyring, reg=reg or FakeWinreg(), **kw)


def test_setup_order_and_wsl_user_from_whoami(fake_keyring):
    w = healthy_wsl()
    res = run_setup(w, fake_keyring)
    assert [r.step for r in res] == ["key", "authorized_keys", "connection_key", "proxy_device",
                                     "mcp_add", "save_config", "autostart", "start", "probe"]
    assert all(r.ok for r in res)
    assert load_config().wsl_user == "wolf"


def test_proxy_device_command(fake_keyring):
    w = healthy_wsl()
    run_setup(w, fake_keyring)
    scripts = [c[1] for c in w.calls]
    assert ("incus config device add dev-ct web-vault proxy listen=tcp:127.0.0.1:8765 "
            "connect=tcp:127.0.0.1:8765 bind=instance") in scripts


def test_mcp_add_command_key_only_in_stdin(fake_keyring):
    w = healthy_wsl()
    run_setup(w, fake_keyring)
    key = get_key(fake_keyring)
    inner = ('read -r k; claude mcp remove --scope user web-vault </dev/null >/dev/null 2>&1; '
             'claude mcp add --transport http --scope user web-vault '
             'http://127.0.0.1:8765/mcp --header "Authorization: Bearer $k"')
    call = [c for c in w.calls if "claude mcp add" in c[1]][0]
    assert call[1] == f"incus exec dev-ct -- su - user1000 -c '{inner}'"
    assert call[2] == key + "\n"
    assert all(key not in c[1] for c in w.calls)


def test_setup_twice_idempotent(fake_keyring):
    w = healthy_wsl(FsWsl)
    w.ak = "ssh-rsa OTHER me@pc\n"
    run_setup(w, fake_keyring)
    key1 = get_key(fake_keyring)
    run_setup(w, fake_keyring)
    lines = w.ak.splitlines()
    assert len([ln for ln in lines if ln.endswith(" web-vault")]) == 1
    assert "ssh-rsa OTHER me@pc" in lines
    assert get_key(fake_keyring) == key1
    joined = "\n".join(c[1] for c in w.calls)
    for rm, add in (("device remove dev-ct web-vault", "device add dev-ct web-vault"),
                    ("claude mcp remove", "claude mcp add")):
        assert joined.count(rm) == joined.count(add) == 2
        assert joined.index(rm) < joined.index(add)
        assert joined.rindex(rm) < joined.rindex(add)


def test_setup_stops_at_first_error_without_key(fake_keyring):
    w = healthy_wsl()
    w.rules.insert(0, (r"claude mcp add", Result(1, "", "boom")))
    res = run_setup(w, fake_keyring)
    assert res[-1].step == "mcp_add" and not res[-1].ok
    assert get_key(fake_keyring) not in res[-1].detail


def test_setup_error_message_scrubs_key(fake_keyring):
    w = healthy_wsl()
    orig = w.sh

    def sh(d, s, **kw):
        if "claude mcp add" in s:
            return Result(1, "", f"bad {kw['stdin'].strip()}")
        return orig(d, s, **kw)

    w.sh = sh
    res = run_setup(w, fake_keyring)
    assert not res[-1].ok and get_key(fake_keyring) not in res[-1].detail


def test_setup_exceptions_become_step_results(fake_keyring):
    def boom(cmd, **kw):
        raise FileNotFoundError("ssh-keygen")

    res = run_setup(healthy_wsl(), fake_keyring, runner=boom)
    assert len(res) == 1 and res[0].step == "key" and not res[0].ok


def test_setup_rejects_empty_fields(fake_keyring):
    w = healthy_wsl()
    bad = ContainerConfig("Ubuntu", "", "u", "")
    res = setup.set_up(w, bad, backend=fake_keyring, reg=FakeWinreg())
    assert len(res) == 1 and not res[0].ok and w.calls == []
    assert res[0].message_key == "container.step.config_empty" and res[0].detail == "container"


def test_setup_start_failure(fake_keyring):
    seen = []
    res = run_setup(healthy_wsl(), fake_keyring,
                    start=lambda **k: seen.append(k) or (False, "refused"))
    assert seen == [{"port": 8765}]
    assert res[-1].step == "start" and not res[-1].ok
    assert res[-1].message_key == "container.step.start_failed"
    assert res[-1].detail == i18n.t("container.state.refused")


@pytest.mark.parametrize("reason", ["no_config", "no_key", "windows_port_busy", "http_failed",
                                    "failed", "no_status", "port_in_use", "key_permissions"])
def test_setup_start_failure_reason_translated(fake_keyring, reason):
    res = run_setup(healthy_wsl(), fake_keyring, start=lambda **k: (False, reason))
    assert res[-1].detail == i18n.t(f"container.state.{reason}")
    assert res[-1].detail != reason


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, d):
        self.t += d


def _st(tunnel):
    return ServiceState(1, tunnel, "", 8765, 0.0)


def test_start_service_restarts_and_waits_for_connected():
    calls, clk = [], Clock()
    states = iter([None, _st("connecting"), _st("connected")])
    ok, last = setup._start_service(
        status=lambda: next(states), stop=lambda: calls.append("stop"),
        popen=lambda *a, **k: calls.append(("popen", k)), command=lambda: "x",
        sleep=clk.sleep, clock=clk)
    assert ok and last == "connected"
    assert calls[0] == "stop" and calls[1][1]["creationflags"] == 0x00000008 | 0x08000000


def test_start_service_fails_with_last_tunnel_state():
    clk = Clock()
    ok, last = setup._start_service(
        status=lambda: _st("port_in_use"), stop=lambda: None, popen=lambda *a, **k: None,
        command=lambda: "x", sleep=clk.sleep, clock=clk)
    assert not ok and last == "port_in_use" and clk.t >= 10


def test_setup_aborts_when_authorized_keys_unreadable(fake_keyring):
    w = healthy_wsl(FsWsl)
    w.ak = "ssh-rsa OTHER me@pc\n"
    w.fail_read = True
    res = run_setup(w, fake_keyring)
    assert res[-1].step == "authorized_keys" and not res[-1].ok
    assert res[-1].message_key == "container.step.authorized_read_failed"
    assert w.ak == "ssh-rsa OTHER me@pc\n"
    assert not any("cat > " in c[1] for c in w.calls)


def test_remove_authorized_read_failure_keeps_file(fake_keyring):
    w = healthy_wsl(FsWsl)
    w.ak = "ssh-rsa OTHER me@pc\n"
    w.fail_read = True
    res = setup.remove(w, CFG, backend=fake_keyring, reg=FakeWinreg(), stop=lambda: False)
    ak = [r for r in res if r.step == "authorized_keys"][0]
    assert not ak.ok and w.ak == "ssh-rsa OTHER me@pc\n"


def test_remove_all_steps(fake_keyring):
    w = healthy_wsl(FsWsl)
    w.ak = "ssh-rsa OTHER me\n"
    reg = FakeWinreg()
    run_setup(w, fake_keyring, reg=reg)
    stopped = []
    res = setup.remove(w, CFG, backend=fake_keyring, reg=reg, stop=lambda: stopped.append(1))
    assert [r.step for r in res] == ["stop_service", "autostart", "proxy_device", "mcp_remove",
                                     "authorized_keys", "ssh_files", "connection_key", "config"]
    assert all(r.ok for r in res) and stopped
    assert "web-vault" not in w.ak and "OTHER" in w.ak
    assert get_key(fake_keyring) is None
    assert not (setup.app_dir() / "ssh").exists()
    assert not (setup.app_dir() / "container.json").exists()
    assert reg.data == {}


def test_remove_wsl_stopped_skips(fake_keyring):
    w = healthy_wsl()
    w.running_list = []
    res = setup.remove(w, CFG, backend=fake_keyring, reg=FakeWinreg(), stop=lambda: False)
    skipped = [r for r in res if r.message_key == "container.step.skipped_wsl_stopped"]
    assert [r.step for r in skipped] == ["proxy_device", "mcp_remove", "authorized_keys"]
    assert w.calls == []


def test_final_probe_codes():
    def probe(ok_code, mcp_code):
        w = FakeWsl()
        w.add(r"/ok", Result(0, ok_code, ""))
        w.add(r"/mcp", Result(0, mcp_code, ""))
        return setup.final_probe(w, CFG)

    assert probe("200", "401").ok
    assert not probe("000", "401").ok
    assert not probe("200", "200").ok
    assert probe("none", "none").ok


def _start(**kw):
    clk = kw.pop("clk")
    kw.setdefault("stop", lambda: None)
    kw.setdefault("popen", lambda *a, **k: None)
    kw.setdefault("command", lambda: "x")
    kw.setdefault("last_error", lambda: None)
    kw.setdefault("clear_error", lambda: None)
    kw.setdefault("port_free", lambda p: True)
    return setup._start_service(sleep=clk.sleep, clock=clk, **kw)


def test_start_service_returns_last_error_reason_quickly():
    clk = Clock()
    cleared, launched = [], []
    ok, last = _start(clk=clk, status=lambda: None, clear_error=lambda: cleared.append(clk.t),
                      popen=lambda *a, **k: launched.append(clk.t),
                      last_error=lambda: "windows_port_busy" if launched else None)
    assert not ok and last == "windows_port_busy" and clk.t < 1
    assert cleared and cleared[0] <= launched[0]  # a stale record is cleared before launching


def test_start_service_waits_for_windows_port_after_stop():
    clk = Clock()
    launched = []
    ok, _ = _start(clk=clk, port=8765, status=lambda: _st("connected"),
                   port_free=lambda p: clk.t >= 1.0,
                   popen=lambda *a, **k: launched.append(clk.t))
    assert ok and 1.0 <= launched[0] < 1.2


def test_start_service_port_wait_is_bounded():
    clk = Clock()
    launched = []
    _start(clk=clk, port=8765, status=lambda: _st("connected"), port_free=lambda p: False,
           popen=lambda *a, **k: launched.append(clk.t))
    assert 5.0 <= launched[0] < 5.2


def test_key_step_restricts_acl_and_forgets_host_key(fake_keyring):
    kh = setup.app_dir() / "ssh" / "known_hosts"
    kh.parent.mkdir(parents=True)
    kh.write_text("web-vault-wsl ssh-ed25519 OLD\n", encoding="utf-8")
    acl_calls = []
    res = run_setup(healthy_wsl(), fake_keyring, acl=acl_calls.append)
    assert res[0].ok
    assert acl_calls == [setup.app_dir() / "ssh" / "id_ed25519"]
    assert "web-vault-wsl" not in kh.read_text(encoding="utf-8")


def test_key_step_acl_failure_is_clean(fake_keyring):
    import subprocess

    def bad(p):
        raise subprocess.CalledProcessError(5, ["icacls"])

    res = run_setup(healthy_wsl(), fake_keyring, acl=bad)
    assert len(res) == 1 and not res[0].ok
    assert res[0].message_key == "container.step.key_acl_failed" and res[0].detail == ""


def test_key_step_default_acl_uses_icacls_via_runner(fake_keyring, monkeypatch):
    monkeypatch.setenv("USERNAME", "max")
    cmds = []

    def runner(cmd, **kw):
        cmds.append(cmd)
        if Path(cmd[0]).stem == "ssh-keygen":
            fake_runner(cmd, **kw)

    setup.set_up(healthy_wsl(), CFG, backend=fake_keyring, reg=FakeWinreg(), runner=runner,
                 start=lambda **k: (True, "connected"),
                 probe=lambda wsl, cfg: StepResult("probe", True, "ok"))
    assert [Path(c[0]).stem for c in cmds] == ["ssh-keygen", "icacls"]
    assert cmds[1][-1] == "max:F"


def _remove_with(w, fake_keyring):
    return {r.step: r for r in setup.remove(w, CFG, backend=fake_keyring, reg=FakeWinreg(),
                                            stop=lambda: False)}


def test_remove_reports_failed_incus_and_mcp():
    from tests.conftest import MemoryKeyring
    w = healthy_wsl(FsWsl)
    w.rules.insert(0, (r"device remove", Result(1, "", "Error: Instance is not running")))
    w.rules.insert(0, (r"claude mcp remove", Result(1, "", "Error: Instance is not running")))
    res = _remove_with(w, MemoryKeyring())
    assert not res["proxy_device"].ok and "not running" in res["proxy_device"].detail
    assert not res["mcp_remove"].ok


def test_remove_already_absent_newer_claude_wording_is_ok():
    # Claude Code 2.1.353 (seen on real WSL): "No MCP server named ... in user scope".
    from tests.conftest import MemoryKeyring
    w = healthy_wsl(FsWsl)
    w.rules.insert(0, (r"claude mcp remove",
                       Result(1, 'No MCP server named "web-vault" in user scope\n', "")))
    assert _remove_with(w, MemoryKeyring())["mcp_remove"].ok


def test_remove_command_not_found_is_a_failure():
    from tests.conftest import MemoryKeyring
    w = healthy_wsl(FsWsl)
    w.rules.insert(0, (r"claude mcp remove", Result(127, "-bash: claude: command not found\n", "")))
    assert not _remove_with(w, MemoryKeyring())["mcp_remove"].ok


def test_remove_already_absent_is_ok():
    from tests.conftest import MemoryKeyring
    w = healthy_wsl(FsWsl)
    w.rules.insert(0, (r"device remove", Result(1, "", "Error: Device doesn't exist")))
    w.rules.insert(0, (r"claude mcp remove",
                       Result(1, 'No user-scoped MCP server found with name: web-vault\n', "")))
    res = _remove_with(w, MemoryKeyring())
    assert res["proxy_device"].ok and res["mcp_remove"].ok


def test_remove_clears_last_error():
    from tests.conftest import MemoryKeyring
    service.write_last_error("no_key")
    _remove_with(healthy_wsl(FsWsl), MemoryKeyring())
    assert service.read_last_error() is None
