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
