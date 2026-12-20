import subprocess
from pathlib import Path

from web_vault.container.sshkey import (
    authorized_line,
    ensure_key,
    key_paths,
    merge_authorized,
    strip_authorized,
)

PUB = "ssh-ed25519 AAAAC3Nza web-vault-pc"
LINE = 'restrict,port-forwarding,permitlisten="127.0.0.1:8765" ssh-ed25519 AAAAC3Nza web-vault'
OTHER = "ssh-rsa BBBB me@host"


def test_authorized_line():
    assert authorized_line(PUB + "\n", 8765) == LINE
    assert authorized_line("ssh-ed25519 AAAAC3Nza", 8765) == LINE


def test_merge_replaces_existing_web_vault_line():
    once = merge_authorized("", LINE)
    twice = merge_authorized(once, LINE)
    assert twice == LINE + "\n"
    assert merge_authorized(LINE.replace("AAAAC3Nza", "OLD") + "\n", LINE) == LINE + "\n"


def test_merge_keeps_other_lines_and_trailing_newline():
    text = f"# note\n\n{OTHER}"
    out = merge_authorized(text, LINE)
    assert out == f"# note\n\n{OTHER}\n{LINE}\n"


def test_strip_removes_only_web_vault():
    text = f"# c\n{OTHER}\n{LINE}\n"
    assert strip_authorized(text) == f"# c\n{OTHER}\n"
    assert strip_authorized(LINE + "\n") == ""


def test_ensure_key_runs_keygen_once(tmp_path):
    calls = []

    def runner(args, **kw):
        calls.append((args, kw))
        priv, pub = key_paths(tmp_path)
        priv.write_text("PRIVATE")
        pub.write_text(PUB + "\n")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    assert ensure_key(tmp_path, runner) == PUB
    assert ensure_key(tmp_path, runner) == PUB
    assert len(calls) == 1
    args, kw = calls[0]
    priv, _ = key_paths(tmp_path)
    assert Path(args[0]).stem == "ssh-keygen"
    assert args[1:] == ["-t", "ed25519", "-N", "", "-C", "web-vault",
                    "-f", str(priv), "-q"]
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW


def test_restrict_acl_command(tmp_path, monkeypatch):
    import pytest

    from web_vault.container.sshkey import restrict_acl

    monkeypatch.setenv("USERNAME", "max")
    calls = []
    restrict_acl(tmp_path / "id_ed25519", lambda cmd, **kw: calls.append((cmd, kw)))
    cmd, kw = calls[0]
    assert cmd == ["icacls", str(tmp_path / "id_ed25519"), "/inheritance:r", "/grant:r", "max:F"]
    assert kw["check"] is True and kw["creationflags"] == subprocess.CREATE_NO_WINDOW

    def failing(cmd, **kw):
        raise subprocess.CalledProcessError(5, cmd)

    with pytest.raises(subprocess.CalledProcessError):
        restrict_acl(tmp_path / "id_ed25519", failing)


def test_forget_host_plain_and_hashed(tmp_path):
    import base64
    import hashlib
    import hmac

    from web_vault.container.sshkey import forget_host

    salt = b"0123456789abcdefghij"
    digest = hmac.new(salt, b"web-vault-wsl", hashlib.sha1).digest()
    hashed = f"|1|{base64.b64encode(salt).decode()}|{base64.b64encode(digest).decode()} ssh-ed25519 AAAH"
    kh = tmp_path / "known_hosts"
    kh.write_text("web-vault-wsl ssh-ed25519 AAAA\nother-host ssh-ed25519 BBBB\n"
                  f"{hashed}\n# web-vault-wsl comment\n", encoding="utf-8")
    forget_host(kh, "web-vault-wsl")
    assert kh.read_text(encoding="utf-8") == "other-host ssh-ed25519 BBBB\n# web-vault-wsl comment\n"
    forget_host(tmp_path / "missing", "web-vault-wsl")  # no file: nothing to do


def test_openssh_tool_prefers_windows_openssh(tmp_path):
    from web_vault.container.sshkey import openssh_tool
    own = tmp_path / "System32" / "OpenSSH" / "ssh.exe"
    own.parent.mkdir(parents=True)
    own.write_bytes(b"")
    git_ssh = r"C:\Program Files\Git\usr\bin\ssh.exe"
    assert openssh_tool("ssh", which=lambda n: git_ssh, system_root=str(tmp_path)) == str(own)


def test_openssh_tool_falls_back_to_path(tmp_path):
    from web_vault.container.sshkey import openssh_tool
    assert openssh_tool("ssh", which=lambda n: rf"C:\x\{n}.exe",
                        system_root=str(tmp_path)) == r"C:\x\ssh.exe"
    assert openssh_tool("ssh", which=lambda n: None, system_root=str(tmp_path)) is None


def test_ensure_key_runs_given_keygen(tmp_path):
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        priv, pub = key_paths(tmp_path)
        priv.write_text("x")
        pub.write_text(PUB)

    ensure_key(tmp_path, runner, keygen=r"C:\Windows\System32\OpenSSH\ssh-keygen.exe")
    assert calls[0][0] == r"C:\Windows\System32\OpenSSH\ssh-keygen.exe"
