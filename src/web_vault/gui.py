"""Site manager window (tkinter). A thin layer over ``forms``; tokens are never shown or copied."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from web_vault import forms
from web_vault.forms import FormError, SiteForm
from web_vault.i18n import t
from web_vault.site import Site
from web_vault.store import SiteNotFound, SiteStore

MASK = "●"
_TEXT_FIELDS = ("name", "url", "user", "header_name", "description", "proxy", "ca_file")


def make_secret_entry(parent: tk.Misc) -> ttk.Entry:
    entry = ttk.Entry(parent, show=MASK, exportselection=False, width=40)
    for event in ("<<Copy>>", "<<Cut>>"):
        entry.bind(event, lambda _e: "break")
    return entry


class _Dialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, title: str):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.error_var = tk.StringVar(master=self)
        self.body = ttk.Frame(self, padding=12)
        self.body.grid(sticky="nsew")
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", lambda _e: self.cancel())

    def _buttons(self, row: int) -> None:
        ttk.Label(self.body, textvariable=self.error_var, foreground="#b00020", wraplength=420).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        bar = ttk.Frame(self.body)
        bar.grid(row=row + 1, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(bar, text=t("gui.cancel"), command=self.cancel).pack(side="right")
        ttk.Button(bar, text=t("gui.save"), command=self.submit, default="active").pack(side="right", padx=(0, 6))
        self.bind("<Return>", self._on_return)

    def _on_return(self, event: tk.Event) -> None:
        if not isinstance(event.widget, tk.Text):  # Enter in a multi-line box adds a line
            self.submit()

    def _clear_secret(self) -> None:
        self.secret_entry.delete(0, "end")

    def cancel(self) -> None:
        self._clear_secret()
        self.destroy()

    def submit(self) -> bool:  # pragma: no cover - overridden
        raise NotImplementedError


class SiteDialog(_Dialog):
    """New site (``site`` is None) or edit an existing one."""

    def __init__(self, parent: tk.Misc, store: SiteStore, site: Site | None):
        super().__init__(parent, t("gui.edit_title" if site else "gui.new_title"))
        self.store = store
        self.site = site
        self.saved = False
        form = forms.form_from_site(site) if site else SiteForm()
        self.vars: dict[str, tk.Variable] = {f: tk.StringVar(master=self, value=getattr(form, f)) for f in _TEXT_FIELDS}
        self.vars["auth"] = tk.StringVar(master=self, value=form.auth)
        self.vars["read_only"] = tk.BooleanVar(master=self, value=form.read_only)
        self.preset_var = tk.StringVar(master=self, value=t("preset.none"))
        self.hint_var = tk.StringVar(master=self)
        self.field_widgets: dict[str, tk.Widget] = {}
        self._build(form)
        self.vars["auth"].trace_add("write", lambda *_: self._update_enabled())
        self._update_enabled()

    def _row(self, row: int, label: str, widget: tk.Widget, field: str | None = None) -> None:
        ttk.Label(self.body, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
        widget.grid(row=row, column=1, sticky="we", pady=2)
        if field:
            self.field_widgets[field] = widget

    def _entry(self, field: str) -> ttk.Entry:
        return ttk.Entry(self.body, textvariable=self.vars[field], width=40)

    def _build(self, form: SiteForm) -> None:
        labels = [t("preset.none")] + [t(f"preset.{k}") for k in forms.PRESETS]
        self._preset_keys = dict(zip(labels[1:], forms.PRESETS, strict=True))
        combo = ttk.Combobox(self.body, textvariable=self.preset_var, values=labels, state="readonly", width=38)
        combo.bind("<<ComboboxSelected>>", lambda _e: self._on_preset())
        r = 0
        if self.site is None:
            self._row(r, t("gui.preset"), combo)
            ttk.Label(self.body, textvariable=self.hint_var, wraplength=320, foreground="#555").grid(
                row=r + 1, column=1, sticky="w"
            )
            r += 2
        self.name_entry = self._entry("name")
        if self.site is not None:
            self.name_entry.configure(state="disabled")
        self._row(r, t("gui.name"), self.name_entry, "name")
        self._row(r + 1, t("gui.url"), self._entry("url"), "url")
        auth = ttk.Frame(self.body)
        for value in ("bearer", "basic", "header"):
            ttk.Radiobutton(auth, text=t(f"gui.auth.{value}"), value=value, variable=self.vars["auth"]).pack(
                side="left", padx=(0, 8)
            )
        self._row(r + 2, t("gui.auth"), auth, "auth")
        self._row(r + 3, t("gui.user"), self._entry("user"), "user")
        self._row(r + 4, t("gui.header_name"), self._entry("header_name"), "header_name")
        self.secret_entry = make_secret_entry(self.body)
        self._row(r + 5, t("gui.secret"), self.secret_entry, "secret")
        if self.site is not None:
            ttk.Label(self.body, text=t("gui.secret_keep"), foreground="#555").grid(row=r + 6, column=1, sticky="w")
        self._row(r + 7, t("gui.description"), self._entry("description"), "description")
        ttk.Checkbutton(self.body, text=t("gui.read_only"), variable=self.vars["read_only"]).grid(
            row=r + 8, column=1, sticky="w", pady=2
        )
        self._advanced = ttk.Frame(self.body)
        toggle = ttk.Button(self.body, text=t("gui.advanced"), command=self._toggle_advanced)
        toggle.grid(row=r + 9, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._advanced_row = r + 10
        self._build_advanced(form)
        if form.proxy or form.ca_file or form.read_post_paths:
            self._toggle_advanced()
        self._buttons(r + 11)

    def _build_advanced(self, form: SiteForm) -> None:
        a = self._advanced
        ttk.Label(a, text=t("gui.proxy")).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        proxy = ttk.Entry(a, textvariable=self.vars["proxy"], width=40)
        proxy.grid(row=0, column=1, sticky="we")
        self.field_widgets["proxy"] = proxy
        ttk.Label(a, text=t("gui.ca_file")).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=2)
        ca = ttk.Frame(a)
        ca_entry = ttk.Entry(ca, textvariable=self.vars["ca_file"], width=30)
        ca_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(ca, text=t("gui.browse"), command=self._choose_ca).pack(side="left", padx=(4, 0))
        ca.grid(row=1, column=1, sticky="we")
        self.field_widgets["ca_file"] = ca_entry
        ttk.Label(a, text=t("gui.read_post_paths")).grid(row=2, column=0, sticky="nw", padx=(0, 8), pady=2)
        self.paths_text = tk.Text(a, width=40, height=3)
        self.paths_text.insert("1.0", form.read_post_paths)
        self.paths_text.grid(row=2, column=1, sticky="we", pady=2)
        self.field_widgets["read_post_paths"] = self.paths_text

    def _toggle_advanced(self) -> None:
        if self._advanced.winfo_ismapped():
            self._advanced.grid_remove()
        else:
            self._advanced.grid(row=self._advanced_row, column=0, columnspan=2, sticky="we")

    def _choose_ca(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("PEM", "*.pem *.crt *.cer"), ("*", "*")])
        if path:
            self.vars["ca_file"].set(path)

    def _on_preset(self) -> None:
        key = self._preset_keys.get(self.preset_var.get())
        if key:
            self.choose_preset(key)
        else:
            self.hint_var.set("")

    def choose_preset(self, key: str) -> None:
        form = forms.apply_preset(self._form(), key)
        self.vars["auth"].set(form.auth)
        self.paths_text.delete("1.0", "end")
        self.paths_text.insert("1.0", form.read_post_paths)
        self.preset_var.set(t(f"preset.{key}"))
        self.hint_var.set(t(f"preset.{key}.hint"))

    def _update_enabled(self) -> None:
        enabled = forms.enabled_fields(self.vars["auth"].get())
        for field in ("user", "header_name"):
            self.field_widgets[field].configure(state="normal" if field in enabled else "disabled")

    def _form(self) -> SiteForm:
        values = {f: self.vars[f].get() for f in _TEXT_FIELDS}
        return SiteForm(
            **values,
            auth=self.vars["auth"].get(),
            read_only=bool(self.vars["read_only"].get()),
            secret=self.secret_entry.get(),
            read_post_paths=self.paths_text.get("1.0", "end"),
        )

    def submit(self) -> bool:
        form = self._form()
        try:
            if self.site is None:
                forms.create_site(self.store, form)
            else:
                forms.update_site(self.store, form, name=self.site.name)
        except FormError as e:
            self.error_var.set(e.text)
            widget = self.field_widgets.get(e.field)
            if widget is not None and str(widget.cget("state")) != "disabled":
                widget.focus_set()
            return False
        except SiteNotFound:
            self.error_var.set(t("gui.site_gone"))
            return False
        self.saved = True
        self._clear_secret()
        self.destroy()
        return True


class SecretDialog(_Dialog):
    def __init__(self, parent: tk.Misc, store: SiteStore, name: str):
        super().__init__(parent, t("gui.secret_title", name=name))
        self.store = store
        self.name = name
        self.saved = False
        self.secret_entry = make_secret_entry(self.body)
        ttk.Label(self.body, text=t("gui.secret")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.secret_entry.grid(row=0, column=1, sticky="we")
        self._buttons(1)
        self.secret_entry.focus_set()

    def submit(self) -> bool:
        try:
            forms.replace_secret(self.store, self.name, self.secret_entry.get())
        except FormError as e:
            self.error_var.set(e.text)
            return False
        except SiteNotFound:
            self.error_var.set(t("gui.site_gone"))
            return False
        self.saved = True
        self._clear_secret()
        self.destroy()
        return True


class MainWindow:
    def __init__(self, root: tk.Tk, store: SiteStore):
        self.root = root
        self.store = store
        self._results: queue.Queue[tuple[bool, str]] = queue.Queue()
        self._testing = False
        root.report_callback_exception = self._report_error
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        columns = ("name", "url", "auth", "read_only")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse", height=10)
        for col, width in zip(columns, (140, 280, 90, 80), strict=True):
            self.tree.heading(col, text=t(f"gui.col.{col}"))
            self.tree.column(col, width=width, stretch=col == "url")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_buttons())
        self.tree.bind("<Double-1>", lambda _e: self.edit())
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text=t("gui.new"), command=self.new).pack(side="left")
        self.selection_buttons = []
        for key, command in (
            ("gui.edit", self.edit),
            ("gui.replace_secret", self.replace_secret),
            ("gui.test", self.test),
            ("gui.remove", self.remove),
        ):
            button = ttk.Button(bar, text=t(key), command=command)
            button.pack(side="left", padx=(6, 0))
            self.selection_buttons.append(button)
        self.test_button = self.selection_buttons[2]
        self.refresh()

    def _report_error(self, exc_type, _exc, _tb) -> None:
        # pythonw has no stderr; the message itself is not shown because it could contain a token.
        messagebox.showerror("web-vault", t("gui.unexpected_error", error=exc_type.__name__), parent=self.root)

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for name in self.store.names():
            try:
                v = self.store.get(name).public_view()
            except SiteNotFound:
                continue
            read_only = t("cli.yes") if v["read_only"] else ""
            self.tree.insert("", "end", iid=name, values=(v["name"], v["base_url"], v["auth"], read_only))
        self._update_buttons()

    def selected(self) -> str | None:
        selection = self.tree.selection()
        return selection[0] if selection else None

    def _update_buttons(self) -> None:
        state = "normal" if self.selected() else "disabled"
        for button in self.selection_buttons:
            button.configure(state=state)
        if self._testing:
            self.test_button.configure(state="disabled")

    def _run_dialog(self, dialog: _Dialog) -> None:
        dialog.grab_set()
        self.root.wait_window(dialog)
        self.refresh()

    def new(self) -> None:
        self._run_dialog(SiteDialog(self.root, self.store, None))

    def edit(self) -> None:
        name = self.selected()
        if not name:
            return
        try:
            site = self.store.get(name)
        except SiteNotFound:
            messagebox.showwarning("web-vault", t("gui.site_gone"), parent=self.root)
            self.refresh()
            return
        self._run_dialog(SiteDialog(self.root, self.store, site))

    def replace_secret(self) -> None:
        name = self.selected()
        if name:
            self._run_dialog(SecretDialog(self.root, self.store, name))

    def remove(self) -> None:
        name = self.selected()
        if name and messagebox.askyesno(
            t("gui.remove"), t("gui.remove_confirm", name=name), default="no", parent=self.root
        ):
            self.store.remove(name)
            self.refresh()

    def test(self) -> None:
        name = self.selected()
        if not name or self._testing:
            return
        self._testing = True
        self.test_button.configure(state="disabled")

        def work() -> None:
            try:
                self._results.put(forms.connection_test(self.store, name))
            except Exception as e:  # never let the worker die silently
                self._results.put((False, type(e).__name__))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(100, self._poll_test, name)

    def _poll_test(self, name: str) -> None:
        try:
            ok, text = self._results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_test, name)
            return
        self._testing = False
        self._update_buttons()
        show = messagebox.showinfo if ok else messagebox.showwarning
        show(t("gui.test_title", name=name), text, parent=self.root)


def run_gui(store: SiteStore | None = None) -> None:
    root = tk.Tk()
    root.title("web-vault")
    root.minsize(560, 320)
    MainWindow(root, store if store is not None else SiteStore())
    root.mainloop()
