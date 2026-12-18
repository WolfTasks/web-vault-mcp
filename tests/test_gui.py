import time
import tkinter as tk

import pytest

from web_vault import forms
from web_vault.forms import SiteForm
from web_vault.store import SiteStore

from web_vault import gui

SECRET = "tok-SECRET-123456"


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"no display: {e}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def store(fake_keyring):
    return SiteStore(fake_keyring)


def add(store, name, **kw):
    form = SiteForm(name=name, url=f"https://{name}.example.com", secret=SECRET, **kw)
    return forms.create_site(store, form)


def fill(dialog, **values):
    for key, value in values.items():
        if key == "secret":
            dialog.secret_entry.delete(0, "end")
            dialog.secret_entry.insert(0, value)
        else:
            dialog.vars[key].set(value)


def test_main_window_lists_sites(root, store):
    add(store, "jira")
    add(store, "wiki", read_only=True)
    window = gui.MainWindow(root, store)
    rows = [window.tree.item(i, "values") for i in window.tree.get_children()]
    assert [r[0] for r in rows] == ["jira", "wiki"]
    assert "jira.example.com" in rows[0][1]
    assert all(SECRET not in str(r) for r in rows)


def test_dialog_new_saves(root, store):
    dialog = gui.SiteDialog(root, store, None)
    fill(dialog, name="jira", url="https://jira.example.com", secret=SECRET)
    assert dialog.submit() is True
    assert store.get("jira").secret == SECRET


def test_dialog_error_keeps_open(root, store):
    dialog = gui.SiteDialog(root, store, None)
    fill(dialog, name="jira", url="http://evil.example", secret=SECRET)
    assert dialog.submit() is False
    assert dialog.error_var.get()
    assert SECRET not in dialog.error_var.get()
    assert dialog.winfo_exists() and dialog.vars["url"].get() == "http://evil.example"
    assert store.names() == []


def test_dialog_secret_with_newline_rejected(root, store):
    dialog = gui.SiteDialog(root, store, None)
    fill(dialog, name="jira", url="https://jira.example.com", secret=SECRET + "\n")
    assert dialog.submit() is False
    assert store.names() == []


def test_secret_entry_masked_and_blocks_copy(root):
    entry = gui.make_secret_entry(root)
    assert entry.cget("show")
    assert str(entry.cget("exportselection")) in ("0", "False")
    for event in ("<<Copy>>", "<<Cut>>"):
        assert "break" in entry.bind(event)


def test_edit_dialog_name_disabled_and_secret_empty(root, store):
    site = add(store, "jira", description="alt")
    dialog = gui.SiteDialog(root, store, site)
    assert str(dialog.name_entry.cget("state")) == "disabled"
    assert dialog.secret_entry.get() == ""
    fill(dialog, description="neu")
    assert dialog.submit() is True
    assert store.get("jira").description == "neu" and store.get("jira").secret == SECRET


def test_preset_sets_auth_and_paths(root, store):
    dialog = gui.SiteDialog(root, store, None)
    dialog.choose_preset("jira-cloud")
    assert dialog.vars["auth"].get() == "basic"
    assert dialog.paths_text.get("1.0", "end").strip() == "/rest/api/3/search/jql"
    assert str(dialog.field_widgets["user"].cget("state")) != "disabled"
    assert str(dialog.field_widgets["header_name"].cget("state")) == "disabled"


def test_secret_dialog_replaces_token(root, store):
    add(store, "jira")
    dialog = gui.SecretDialog(root, store, "jira")
    dialog.secret_entry.insert(0, "new-SECRET-7890")
    assert dialog.submit() is True
    assert store.get("jira").secret == "new-SECRET-7890"


def test_callback_errors_are_shown_without_message(root, store, monkeypatch):
    shown = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text, **kw: shown.append(text))
    gui.MainWindow(root, store)
    try:
        raise RuntimeError("tok-SECRET-123456 leaked?")
    except RuntimeError as e:
        root.report_callback_exception(type(e), e, e.__traceback__)
    assert len(shown) == 1 and "RuntimeError" in shown[0] and SECRET not in shown[0]


def test_edit_of_removed_site_reports_and_refreshes(root, store, monkeypatch):
    shown = []
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda title, text, **kw: shown.append(text))
    add(store, "jira")
    window = gui.MainWindow(root, store)
    window.tree.selection_set("jira")
    store.remove("jira")
    window.edit()
    assert shown and window.tree.get_children() == ()


def test_return_in_paths_box_does_not_submit(root, store, monkeypatch):
    # Synthetic key events are not delivered without real window focus on Windows,
    # so the <Return> handler is called directly with the widget the key came from.
    from types import SimpleNamespace

    dialog = gui.SiteDialog(root, store, None)
    calls = []
    monkeypatch.setattr(dialog, "submit", lambda: calls.append(1))
    assert dialog.bind("<Return>")
    dialog._on_return(SimpleNamespace(widget=dialog.paths_text))
    assert calls == []
    dialog._on_return(SimpleNamespace(widget=dialog.field_widgets["url"]))
    assert calls == [1]


def test_test_button_stays_disabled_while_running(root, store, monkeypatch):
    import threading

    add(store, "jira")
    release = threading.Event()
    monkeypatch.setattr(gui.forms, "connection_test", lambda s, n: (release.wait(5), (True, "ok"))[1])
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **kw: None)
    window = gui.MainWindow(root, store)
    window.tree.selection_set("jira")
    window._update_buttons()
    window.test()
    window.tree.selection_set("jira")
    window._update_buttons()
    assert str(window.test_button.cget("state")) == "disabled"
    release.set()


# --- container mode -------------------------------------------------------

from typing import get_args  # noqa: E402

from web_vault import i18n  # noqa: E402
from web_vault.container.config import ContainerConfig  # noqa: E402
from web_vault.container.service import ServiceState  # noqa: E402
from web_vault.container.setup import Check, StepResult  # noqa: E402
from web_vault.container.tunnel import TunnelState  # noqa: E402
from web_vault.container.wsl import Result  # noqa: E402

from tests.container.fakes import FakeWsl  # noqa: E402

OK_CHECKS = [
    Check(i, True)
    for i in ("ssh_exe", "distro_running", "sshd", "incus", "container", "claude", "port_windows", "port_wsl")
]
SSHD_CMD = "sudo apt install openssh-server && sudo systemctl enable --now ssh"


def failing_sshd():
    return [Check("sshd", False, "container.hint.sshd", SSHD_CMD) if c.id == "sshd" else c for c in OK_CHECKS]


def make_dialog(root, checks, setup=None, remover=None, **kw):
    wsl = FakeWsl(running=["Ubuntu"], distros=["Ubuntu"])
    dialog = gui.ContainerDialog(
        root,
        wsl,
        checks_fn=lambda _w, cfg: checks,
        setup_fn=setup or (lambda _w, cfg: []),
        remove_fn=remover or (lambda _w, cfg: []),
        containers_fn=lambda _w, distro: ["dev-ct"],
        user_fn=lambda _w, distro, ct: "user1000",
        load_fn=lambda: ContainerConfig("Ubuntu", "dev-ct", "user1000", "me", 8765),
        **kw,
    )
    return dialog


def settle(root, dialog):
    for _ in range(300):
        root.update()
        if not dialog.busy:
            return
        time.sleep(0.01)
    raise AssertionError("dialog stayed busy")


def test_main_window_container_button_and_status(root, store):
    window = gui.MainWindow(root, store, status_fn=lambda: None)
    assert window.container_status.cget("text") == i18n.t("container.status.off")
    assert window.container_button.cget("text") == i18n.t("gui.container")
    state = ServiceState(pid=1, tunnel="connected", detail="", port=8765, updated=0.0)
    window.status_fn = lambda: state
    window.update_container_status()
    assert i18n.t("container.state.connected") in window.container_status.cget("text")


@pytest.mark.parametrize("lang", ["de", "en"])
def test_status_texts_for_states(monkeypatch, lang):
    monkeypatch.setenv("WEB_VAULT_LANG", lang)
    for state in get_args(TunnelState):
        assert i18n.t(f"container.state.{state}")


@pytest.mark.parametrize("lang", ["de", "en"])
def test_hint_and_step_texts_exist(monkeypatch, lang):
    monkeypatch.setenv("WEB_VAULT_LANG", lang)
    for cid in [c.id for c in OK_CHECKS]:
        assert i18n.t(f"container.hint.{cid}")
        assert i18n.t(f"container.check.{cid}")
    for step in ("key", "authorized_keys", "connection_key", "proxy_device", "mcp_add", "save_config",
                 "autostart", "start", "probe", "config", "wsl_user", "stop_service", "mcp_remove",
                 "ssh_files"):
        assert i18n.t(f"container.stepname.{step}")


def test_dialog_shows_hint_for_failed_check(root):
    dialog = make_dialog(root, failing_sshd())
    settle(root, dialog)
    assert str(dialog.setup_button.cget("state")) == "disabled"
    assert [e.get() for e in dialog.hint_entries] == [SSHD_CMD]
    assert str(dialog.hint_entries[0].cget("state")) == "readonly"
    assert i18n.t("container.hint.sshd") in dialog.hint_texts()


def test_dialog_setup_enabled_when_all_ok(root):
    dialog = make_dialog(root, OK_CHECKS)
    settle(root, dialog)
    assert str(dialog.setup_button.cget("state")) == "normal"
    assert dialog.vars["container"].get() == "dev-ct"
    assert dialog.vars["user"].get() == "user1000"


def test_dialog_invalid_port_blocks_checks(root):
    calls = []
    dialog = make_dialog(root, OK_CHECKS)
    settle(root, dialog)
    dialog._checks_fn = lambda *_a: calls.append(1) or OK_CHECKS
    dialog.vars["port"].set("80")
    dialog.recheck()
    assert calls == []
    assert dialog.error_var.get() == i18n.t("container.port_invalid")
    assert str(dialog.setup_button.cget("state")) == "disabled"


def test_dialog_setup_shows_step_results(root):
    steps = [StepResult("key", True), StepResult("authorized_keys", False, "container.step.failed", "boom")]
    dialog = make_dialog(root, OK_CHECKS, setup=lambda _w, cfg: steps)
    settle(root, dialog)
    dialog.setup()
    settle(root, dialog)
    text = dialog.results_text()
    assert "✓" in text and "✗" in text
    assert i18n.t("container.stepname.authorized_keys") in text
    assert i18n.t("container.step.failed", detail="boom") in text


def test_dialog_remove_asks_and_shows_results(root, monkeypatch):
    answers = []
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: answers.append(1) or True)
    dialog = make_dialog(root, OK_CHECKS, remover=lambda _w, cfg: [StepResult("stop_service", True)])
    settle(root, dialog)
    dialog.remove()
    settle(root, dialog)
    assert answers == [1]
    assert i18n.t("container.stepname.stop_service") in dialog.results_text()


def test_dialog_destroyed_with_pending_poll_raises_nothing(root):
    errors = []
    root.report_callback_exception = lambda *a: errors.append(a)
    dialog = make_dialog(root, OK_CHECKS)
    dialog.destroy()  # window-manager style close, poll still scheduled
    for _ in range(20):
        root.update()
        time.sleep(0.01)
    assert errors == []


def test_dialog_close_refused_while_steps_run(root):
    import threading
    gate = threading.Event()
    dialog = make_dialog(root, OK_CHECKS, setup=lambda _w, cfg: gate.wait(5) and [])
    settle(root, dialog)
    dialog.setup()
    dialog.cancel()
    assert dialog.winfo_exists()
    assert dialog.error_var.get() == i18n.t("container.close_blocked")
    gate.set()
    settle(root, dialog)
    dialog.cancel()
    assert not dialog.winfo_exists()


def test_dialog_close_works_when_idle(root):
    dialog = make_dialog(root, OK_CHECKS)
    settle(root, dialog)
    dialog.cancel()
    assert not dialog.winfo_exists()


def test_status_off_shows_last_error_when_configured(root, store):
    cfg = ContainerConfig("Ubuntu", "dev-ct", "user1000", "me", 8765)
    window = gui.MainWindow(root, store, status_fn=lambda: None,
                            last_error_fn=lambda: "windows_port_busy", config_fn=lambda: cfg)
    assert window.container_status.cget("text") == i18n.t(
        "container.status.off_reason", reason=i18n.t("container.state.windows_port_busy"))
    window.config_fn = lambda: None  # not set up: no stale reason shown
    window.update_container_status()
    assert window.container_status.cget("text") == i18n.t("container.status.off")


def test_status_tick_survives_exceptions(root, store, monkeypatch):
    scheduled = []
    window = gui.MainWindow(root, store, status_fn=lambda: None, last_error_fn=lambda: None)
    monkeypatch.setattr(window.root, "after", lambda ms, fn, *a: scheduled.append(fn))

    def boom():
        raise OSError("state file locked")

    window.status_fn = boom
    window._tick_status()  # must not raise
    assert scheduled == [window._tick_status]
