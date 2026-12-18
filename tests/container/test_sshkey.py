import subprocess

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
    assert args == ["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "web-vault",
                    "-f", str(priv), "-q"]
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW
