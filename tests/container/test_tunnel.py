import io
from pathlib import Path

from tests.container.fakes import FakeWsl
from web_vault.container.config import ContainerConfig
from web_vault.container.tunnel import Backoff, TunnelGuard, classify, ssh_command
from web_vault.container.wsl import Result

CFG = ContainerConfig(distro="Ubuntu", container="c", container_user="u", wsl_user="user")
KEY = Path("C:/k/id_ed25519")
KH = Path("C:/k/known_hosts")


def test_ssh_command():
    cmd = ssh_command(CFG, "172.20.1.2", KEY, KH)
    assert cmd[-1] == "user@172.20.1.2"
    for flag in ("-N", "-T"):
        assert cmd.count(flag) == 1
    assert "127.0.0.1:8765:127.0.0.1:8765" in cmd
    assert cmd[cmd.index("-R") + 1] == "127.0.0.1:8765:127.0.0.1:8765"
    assert cmd[cmd.index("-i") + 1] == str(KEY)
    opts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-o"]
    for o in ("IdentitiesOnly=yes", "BatchMode=yes", "ExitOnForwardFailure=yes",
              "ServerAliveInterval=15", "ServerAliveCountMax=3",
              "StrictHostKeyChecking=accept-new", "UserKnownHostsFile=C:/k/known_hosts",
              "HostKeyAlias=web-vault-wsl"):
        assert o in opts


def test_classify():
    assert classify("Error: remote port forwarding failed for listen port 8765") == "port_in_use"
    assert classify("user@h: Permission denied (publickey).") == "key_rejected"
    assert classify("ssh: connect to host x port 22: Connection refused") == "refused"
    assert classify("Connection timed out") == "refused"
    assert classify("@@ REMOTE HOST IDENTIFICATION HAS CHANGED! @@") == "host_key_changed"


def test_classify_key_permissions():
    text = ("@@@ WARNING: UNPROTECTED PRIVATE KEY FILE! @@@\n"
            "Permissions for 'C:/k/id_ed25519' are too open.\nbad permissions: ignore key\n"
            "user@h: Permission denied (publickey).")
    assert classify(text) == "key_permissions"
    assert classify("Load key \"x\": bad permissions") == "key_permissions"


def test_known_hosts_path_with_space_is_one_quoted_value():
    kh = Path("C:/Users/Max Muster/AppData/Local/web-vault-mcp/ssh/known_hosts")
    cmd = ssh_command(CFG, "172.20.1.2", Path("C:/Users/Max Muster/id_ed25519"), kh)
    opt = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-o" and cmd[i + 1].startswith("UserKnown")]
    assert opt == ['UserKnownHostsFile="C:/Users/Max Muster/AppData/Local/web-vault-mcp/ssh/known_hosts"']
    import shlex
    # as OpenSSH splits the option value: the quoted path stays one word
    assert shlex.split(opt[0].split("=", 1)[1]) == [kh.as_posix()]
    assert cmd[cmd.index("-i") + 1] == str(Path("C:/Users/Max Muster/id_ed25519"))


def test_known_hosts_path_without_space_is_unquoted():
    # Git for Windows' ssh.exe (MSYS) rejects the escaped quotes with "invalid quotes".
    cmd = ssh_command(CFG, "172.20.1.2", KEY, KH)
    assert all('"' not in a for a in cmd)


def test_ssh_command_uses_given_exe():
    exe = r"C:\Windows\System32\OpenSSH\ssh.exe"
    assert ssh_command(CFG, "172.20.1.2", KEY, KH, exe=exe)[0] == exe
    assert ssh_command(CFG, "172.20.1.2", KEY, KH)[0] == "ssh.exe"


def test_guard_rejects_str_identity():
    import pytest
    with pytest.raises(TypeError):
        TunnelGuard(CFG, FakeWsl(), "not-a-path-but-a-secret", KH, on_state=lambda s, d: None)


def test_backoff():
    b = Backoff()
    assert [b.next_delay(0) for _ in range(7)] == [2, 4, 8, 16, 32, 60, 60]
    assert b.next_delay(61) == 2
    assert b.next_delay(0) == 4


class FakeProc:
    """Exits when clock reaches end_at (None = runs until terminated)."""

    def __init__(self, clock, end_at=None, stderr=""):
        self.clock = clock
        self.end_at = end_at
        self.stderr = io.BytesIO(stderr.encode())
        self.terminated = False
        self.killed = False

    def poll(self):
        if self.terminated:
            return -15
        if self.end_at is not None and self.clock.t >= self.end_at:
            return 255
        return None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.poll()


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(wsl, procs, *, max_sleeps=50):
    clock = Clock()
    states, sleeps, cmds = [], [], []
    holder = {}

    def sleep(d):
        sleeps.append(d)
        clock.t += d
        if len(sleeps) >= max_sleeps:
            holder["g"].stop()

    def popen(cmd, **kw):
        cmds.append((cmd, kw))
        p = procs.pop(0)
        p.clock = clock
        return p

    g = TunnelGuard(CFG, wsl, KEY, KH, popen=popen, sleep=sleep, clock=clock,
                    on_state=lambda s, d: states.append((s, d)))
    holder["g"] = g
    return g, states, sleeps, cmds, clock


def test_guard_waits_when_wsl_stopped():
    g, states, sleeps, cmds, _ = make(FakeWsl(running=[]), [], max_sleeps=2)
    g.run()
    assert states[0][0] == "wsl_stopped"
    assert cmds == [] and sleeps
    assert states[-1][0] == "stopped"


def test_guard_refreshes_ip_each_attempt():
    wsl = FakeWsl(running=["Ubuntu"])
    ips = iter(["172.20.1.2 fd00::1\n", "172.20.9.9\n"])
    wsl.add("hostname -I", Result(0, "x", ""))

    def sh(distro, script, *, stdin=None, timeout=30):
        return Result(0, next(ips), "")

    wsl.sh = sh
    procs = [FakeProc(None, end_at=0, stderr="Connection refused"),
             FakeProc(None, end_at=0, stderr="Connection refused")]
    g, states, sleeps, cmds, _ = make(wsl, procs, max_sleeps=2)
    g.run()
    assert [c[0][-1] for c in cmds] == ["user@172.20.1.2", "user@172.20.9.9"]
    assert all("HostKeyAlias=web-vault-wsl" in c[0] for c in cmds)
    kw = cmds[0][1]
    assert kw["stdin"] is not None and kw["creationflags"]


def test_guard_port_in_use_backs_off():
    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add("hostname -I", Result(0, "172.20.1.2\n", ""))
    err = "Error: remote port forwarding failed for listen port 8765"
    procs = [FakeProc(None, end_at=0, stderr=err) for _ in range(3)]
    g, states, sleeps, cmds, _ = make(wsl, procs, max_sleeps=3)
    g.run()
    assert ("port_in_use", err) in states
    assert sleeps[0] >= 2 and sleeps[1] >= sleeps[0] and sleeps[2] >= sleeps[1]


def test_guard_connected_state():
    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add("hostname -I", Result(0, "172.20.1.2\n", ""))
    g, states, sleeps, cmds, clock = make(wsl, [FakeProc(None)], max_sleeps=10)
    g.run()
    names = [s for s, _ in states]
    assert names.index("connecting") < names.index("connected")
    assert clock.t >= 2.0


def test_stop_terminates_ssh():
    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add("hostname -I", Result(0, "172.20.1.2\n", ""))
    proc = FakeProc(None)
    g, states, *_ = make(wsl, [proc], max_sleeps=10)
    g.run()
    assert proc.terminated
    assert states[-1][0] == "stopped"


def test_detail_truncated():
    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add("hostname -I", Result(0, "172.20.1.2\n", ""))
    procs = [FakeProc(None, end_at=0, stderr="x" * 5000)]
    g, states, *_ = make(wsl, procs, max_sleeps=1)
    g.run()
    assert max(len(d) for _, d in states) == 2000


def test_exception_in_on_state_still_terminates_ssh():
    import pytest

    wsl = FakeWsl(running=["Ubuntu"])
    wsl.add("hostname -I", Result(0, "172.20.1.2\n", ""))
    proc = FakeProc(None)
    g, states, *_ = make(wsl, [proc], max_sleeps=10)
    calls = []

    def boom(state, detail):
        calls.append(state)
        if state == "connected":
            raise RuntimeError("ui gone")

    g._on_state = boom
    with pytest.raises(RuntimeError):
        g.run()
    assert proc.terminated
    assert g._proc is None
    assert calls[-1] == "stopped"
