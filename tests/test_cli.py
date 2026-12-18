from dataclasses import replace

import pytest

import web_vault.server
from web_vault.cli import main
from web_vault.store import SiteStore

SECRET = "tok-SECRET-123456"


@pytest.fixture
def store(fake_keyring):
    return SiteStore(fake_keyring)


def run(store, argv, answer=SECRET):
    return main(argv, store=store, getpass_fn=lambda prompt="": answer)


def add_args(name="firmen-jira", *extra):
    return ["add", name, "--url", "https://jira.example.com", "--auth", "bearer", *extra]


def test_add_prompts_secret_and_stores(store, capsys):
    assert run(store, add_args()) == 0
    assert store.get("firmen-jira").secret == SECRET
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


@pytest.mark.parametrize("bad", ["short", " leading-space-1", "trailing-space-1 ", "line\nbreak-123456"])
def test_add_rejects_bad_secret(store, capsys, bad):
    assert run(store, add_args(), answer=bad) != 0
    assert store.names() == []
    assert "Token" in capsys.readouterr().err


def test_add_rejects_existing_name(store, capsys):
    assert run(store, add_args()) == 0
    assert run(store, add_args()) != 0
    assert "set-secret" in capsys.readouterr().err


def test_add_invalid_site_reports_error(store, capsys):
    assert run(store, ["add", "x", "--url", "http://evil.example.com", "--auth", "bearer"]) != 0
    assert store.names() == []
    assert "https" in capsys.readouterr().err


def test_add_preset_jira_dc(store):
    assert run(store, add_args("a", "--preset", "jira-dc")) == 0
    assert store.get("a").read_post_paths == ("/rest/api/2/search",)


def test_add_preset_jira_cloud_and_explicit_wins(store):
    assert run(store, add_args("a", "--preset", "jira-cloud")) == 0
    assert store.get("a").read_post_paths == ("/rest/api/3/search/jql",)
    assert run(store, add_args("b", "--preset", "jira-dc", "--read-post-path", "/x")) == 0
    assert store.get("b").read_post_paths == ("/x",)


def test_add_all_options(store):
    argv = [
        "add", "c", "--url", "https://c.example.com/base", "--auth", "basic", "--user", "me",
        "--description", "Kunde", "--read-only", "--ca-file", "ca.pem", "--proxy", "http://p:8080",
    ]  # fmt: skip
    assert run(store, argv) == 0
    s = store.get("c")
    assert (s.username, s.description, s.read_only, s.ca_file, s.proxy) == (
        "me", "Kunde", True, "ca.pem", "http://p:8080",
    )  # fmt: skip


def test_set_secret_replaces_only_secret(store):
    run(store, add_args("a", "--description", "d", "--read-only", "--preset", "jira-dc"))
    before = store.get("a")
    assert run(store, ["set-secret", "a"], answer="new-SECRET-987654") == 0
    after = store.get("a")
    assert after.secret == "new-SECRET-987654"
    assert replace(after, secret=before.secret) == before


def test_set_secret_rejects_short(store):
    run(store, add_args("a"))
    assert run(store, ["set-secret", "a"], answer="short") != 0
    assert store.get("a").secret == SECRET


def test_list_shows_no_secret(store, capsys):
    run(store, add_args("a", "--description", "Mein Jira", "--read-only"))
    capsys.readouterr()
    assert run(store, ["list"]) == 0
    out = capsys.readouterr().out
    assert SECRET not in out
    assert "a" in out and "jira.example.com" in out and "bearer" in out and "Mein Jira" in out
    assert "read_only" in out or "schreibgeschützt" in out


def test_list_empty(store, capsys):
    assert run(store, ["list"]) == 0
    assert capsys.readouterr().out.strip()


def test_test_command_prints_status_only(store, capsys, respx_mock):
    run(store, add_args("a"))
    respx_mock.get("https://jira.example.com/").respond(200, text="BODY-CONTENT")
    capsys.readouterr()
    assert run(store, ["test", "a"]) == 0
    out = capsys.readouterr().out
    assert "200" in out
    assert "BODY-CONTENT" not in out
    assert SECRET not in out


def test_test_command_nonzero_on_error_status(store, capsys, respx_mock):
    run(store, add_args("a"))
    respx_mock.get("https://jira.example.com/").respond(401, text="nope")
    assert run(store, ["test", "a"]) == 1
    assert "401" in capsys.readouterr().out


def test_test_command_network_failure(store, capsys, respx_mock):
    import httpx

    run(store, add_args("a"))
    respx_mock.get("https://jira.example.com/").mock(side_effect=httpx.ConnectError("boom"))
    assert run(store, ["test", "a"]) == 1
    assert SECRET not in capsys.readouterr().out


def test_remove(store):
    run(store, add_args("a"))
    assert run(store, ["remove", "a"]) == 0
    assert store.names() == []


@pytest.mark.parametrize("cmd", ["remove", "test", "set-secret"])
def test_unknown_site_message(store, capsys, cmd):
    run(store, add_args("firmen-jira"))
    capsys.readouterr()
    assert run(store, [cmd, "nope"]) != 0
    err = capsys.readouterr().err
    assert "firmen-jira" in err and "nope" in err


def test_serve_calls_run(store, monkeypatch):
    calls = []
    monkeypatch.setattr(web_vault.server, "run", lambda: calls.append(1))
    assert run(store, ["serve"]) == 0
    assert calls == [1]


def test_add_rejects_proxy_with_userinfo_without_printing_it(store, capsys):
    assert run(store, add_args("x", "--proxy", "http://u:p4ss@h:8080")) != 0
    out = capsys.readouterr()
    assert "p4ss" not in out.out + out.err and "h:8080" not in out.out + out.err
    assert store.names() == []


def test_cli_english(store, capsys, monkeypatch):
    monkeypatch.setenv("WEB_VAULT_LANG", "en")
    assert run(store, add_args(), answer="short") != 0
    err = capsys.readouterr().err
    assert "token" in err.lower() and "zu kurz" not in err


def test_cli_purge_requires_confirmation(store):
    assert run(store, add_args()) == 0
    assert main(["purge"], store=store, input_fn=lambda prompt="": "") != 0
    assert store.names() == ["firmen-jira"]


def test_cli_purge_confirmed(store):
    assert run(store, add_args()) == 0
    assert main(["purge"], store=store, input_fn=lambda prompt="": "j") == 0
    assert store.names() == []


def test_cli_purge_yes(store):
    assert run(store, add_args()) == 0
    assert main(["purge", "--yes"], store=store, input_fn=lambda prompt="": pytest.fail("asked")) == 0
    assert store.names() == []


def test_module_entrypoint():
    import subprocess
    import sys

    result = subprocess.run([sys.executable, "-m", "web_vault", "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and "purge" in result.stdout and "gui" in result.stdout


def test_cli_container_status_prints_state(store, monkeypatch, capsys):
    from web_vault.container import service

    monkeypatch.setattr(service, "status",
                        lambda: service.ServiceState(4711, "connected", "", 8765, 1.0))
    assert run(store, ["container", "status"]) == 0
    out = capsys.readouterr().out
    assert "4711" in out and "connected" in out


def test_cli_container_status_not_running(store, monkeypatch, capsys):
    from web_vault.container import service

    monkeypatch.setattr(service, "status", lambda: None)
    assert run(store, ["container", "status"]) == 1
    assert capsys.readouterr().out.strip()


def test_cli_container_default_is_run(store, monkeypatch):
    from web_vault.container import service

    monkeypatch.setattr(service, "run_service", lambda: 0)
    assert run(store, ["container"]) == 0


def test_cli_container_run_exit_codes_print_message(store, monkeypatch, capsys):
    from web_vault.container import service

    monkeypatch.setattr(service, "run_service", lambda: 2)
    assert run(store, ["container", "run"]) == 2
    assert capsys.readouterr().err.strip()


def test_cli_container_stop(store, monkeypatch, capsys):
    from web_vault.container import service

    monkeypatch.setattr(service, "stop_service", lambda: True)
    assert run(store, ["container", "stop"]) == 0
    assert capsys.readouterr().out.strip()


def test_cli_serve_unchanged(store, monkeypatch):
    calls = []
    monkeypatch.setattr(web_vault.server, "run", lambda: calls.append(1))
    assert run(store, ["serve"]) == 0
    assert calls == [1]


def test_cli_container_status_shows_last_start_error(store, monkeypatch, capsys):
    from web_vault.container import service

    monkeypatch.setattr(service, "status", lambda: None)
    monkeypatch.setattr(service, "read_last_error", lambda: "windows_port_busy")
    assert run(store, ["container", "status"]) == 1
    from web_vault.i18n import t

    assert t("container.state.windows_port_busy") in capsys.readouterr().out
