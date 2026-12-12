# Installer und Verwaltungsfenster – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** web-vault-mcp bekommt ein zweisprachiges tkinter-Verwaltungsfenster für Seiten und Token sowie eine Setup-Datei (Inno Setup, mitgeliefertes offizielles Python), die per GitHub Actions als Release gebaut wird.

**Architecture:** Die Formularlogik (Vorlagen, Token-Prüfung, Eingaben → `Site`, Speichern, Verbindungstest) wandert in das tkinter-freie Modul `forms.py`, das CLI und Fenster gemeinsam nutzen; alle Texte laufen über `i18n.py`. `gui.py` ist eine dünne tkinter-Schicht darüber. Ein PowerShell-Build-Skript legt eine relokierbare PSF-Python-Distribution mit dem Paket an und ruft Inno Setup; dasselbe Skript läuft lokal und in CI.

**Tech Stack:** Python 3.14 (Paket weiter `>=3.12`), tkinter/ttk, `keyring`, `mcp`, `httpx`; Tests `pytest`; Build: PowerShell 5.1, Inno Setup 6 (`iscc`), `pip-tools` (Lock mit Hashes), GitHub Actions `windows-latest`.

**Spec:** `docs/superpowers/specs/2026-12-12-installer-und-gui-design.md`

## Global Constraints

- Ein Token erscheint nie in Fenster, Datei, Log, Zwischenablage, Kommandozeile oder Fehlermeldung; Token-Feld immer maskiert, nie vorbefüllt, Kopieren/Ausschneiden unterbunden, nach Speichern/Abbrechen geleert.
- Fenster und CLI nutzen dieselbe Validierung (`Site`, `check_secret`); nichts wird im Fenster weniger streng geprüft. Token werden nicht getrimmt, sondern abgelehnt (wie heute die CLI).
- Sprache: Deutsch, wenn die Windows-Anzeigesprache Deutsch ist, sonst Englisch; Override per Umgebungsvariable `WEB_VAULT_LANG` (`de`/`en`). Beide Sprachen haben dieselben Schlüssel.
- Keyring-Format unverändert (Dienst `web-vault-mcp`, Index `__index__`).
- Installation pro Benutzer nach `%LOCALAPPDATA%\Programs\web-vault-mcp\`, `PrivilegesRequired=lowest`, Windows 10/11 x64.
- Gebündeltes Python: 3.14.x, Version und SHA256 fest im Build-Skript; Abhängigkeiten aus `installer/requirements.txt` mit `--require-hashes`.
- MCP-Eintrag: `claude mcp add --scope user web-vault -- "<Ziel>\python\python.exe" -m web_vault serve`, immer über `cmd.exe /c` (claude ist oft `claude.cmd`).
- Deinstallieren/Aktualisieren löscht Seiten nie ungefragt; Vorgabe der Lösch-Frage ist Nein.
- Installer ändert `~/.claude/settings.json` nicht.
- Lizenz MIT. `README.md` englisch, `README.de.md` deutsch.
- Bestehende CLI-Befehle und ihr Verhalten bleiben; die 173 bestehenden Tests bleiben grün (Tests laufen mit `WEB_VAULT_LANG=de`).
- Repo-Konventionen: Arbeit auf Branch `feat/installer-gui`; Conventional Commits mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; nur explizite Pfade stagen.

## Review Focus

1. Token mit angehängtem Zeilenumbruch/Leerzeichen ins Fenster eingefügt → klare Fehlermeldung am Dialog, nichts gespeichert, Eingaben bleiben stehen (Test in Task 2).
2. Bearbeiten mit leerem Token-Feld, aber geänderter Anmeldeart auf Basic ohne Benutzer → Fehler, die gespeicherte Seite bleibt unverändert inkl. Token (Test in Task 2).
3. Verbindungstest gegen nicht erreichbaren Host → Text mit Status 0 und Hinweis, keine Ausnahme, Fenster bleibt bedienbar (Test in Task 2; Thread in Task 4).
4. `purge`, wenn Index auf nicht mehr vorhandene Einträge zeigt → läuft durch, Index ist danach weg (Test in Task 3).
5. Benutzername mit Leerzeichen und Umlaut im Installationspfad (`C:\Users\Jörg Müller\…`) → Python startet, `claude mcp add` bekommt den Pfad korrekt gequotet (CI-Rauchtest installiert in ein solches Verzeichnis, Task 7).

## Dateistruktur

| Datei | Verantwortung |
|---|---|
| `src/web_vault/site.py` (ändern) | `SiteError` bekommt `code` |
| `src/web_vault/i18n.py` (neu) | Sprache erkennen, Texte de/en, `t()` |
| `src/web_vault/forms.py` (neu) | Vorlagen, `check_secret`, `SiteForm`, Speichern, Verbindungstest |
| `src/web_vault/cli.py` (ändern) | nutzt `forms`/`i18n`; neue Befehle `gui`, `purge` |
| `src/web_vault/store.py` (ändern) | `purge()` |
| `src/web_vault/__main__.py` (neu) | `python -m web_vault` = CLI |
| `src/web_vault/gui.py` (neu) | tkinter-Fenster |
| `scripts/smoke_stdio.py` (ändern) | Befehl per Argument wählbar |
| `installer/build.ps1`, `installer/requirements.in`, `installer/requirements.txt`, `installer/web-vault.iss` (neu) | Build und Setup |
| `.github/workflows/release.yml` (neu) | Release bei Tag `v*` |
| `LICENSE`, `README.md`, `README.de.md`, `pyproject.toml` (neu/ändern) | Doku, Lizenz, Version 0.2.0 |

---

### Task 0: Branch

- [ ] `git switch -c feat/installer-gui` von `main`; `.venv\Scripts\python -m pytest -q` → `173 passed`.

### Task 1: Fehlercodes und Übersetzungen

**Files:**
- Modify: `src/web_vault/site.py`, `tests/conftest.py`
- Create: `src/web_vault/i18n.py`, `tests/test_i18n.py`
- Test: `tests/test_site.py`

**Interfaces:**
- Produces:
  - `class SiteError(ValueError)`: `__init__(self, code: str, message: str)`, Attribut `code`; `str(e)` bleibt die bisherige englische Meldung (Server und bestehende Tests nutzen sie).
  - Codes: `name`, `auth`, `basic_user`, `header_name`, `read_post_paths`, `url_invalid`, `url_host`, `url_scheme`, `url_credentials`, `url_query`, `proxy_invalid`, `proxy_scheme`, `proxy_credentials`.
  - `i18n.detect_language() -> Literal["de","en"]`: `WEB_VAULT_LANG` wenn `de`/`en`; sonst auf Windows `ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07` → `de`; sonst `en`.
  - `i18n.t(key: str, **kwargs) -> str`: Text in der erkannten Sprache, `str.format(**kwargs)`; unbekannter Schlüssel → `KeyError`.
  - `i18n.MESSAGES: dict[str, dict[str, str]]`.
  - `i18n.site_error_text(e: SiteError) -> str` = `t("site." + e.code)`.

- [ ] **Step 1: Tests schreiben**
  - `tests/conftest.py`: autouse-Fixture `monkeypatch.setenv("WEB_VAULT_LANG", "de")`.
  - `test_i18n.py`: `test_languages_have_same_keys` (`MESSAGES["de"].keys() == MESSAGES["en"].keys()`); `test_env_override` (`en` → `t("site.url_scheme")` enthält `https`, englisch; `de` → deutscher Text); `test_every_site_error_code_translated` (für jeden Code oben existiert `site.<code>` in beiden Sprachen); `test_unknown_key_raises`.
  - `test_site.py`: parametrisiert über ungültige Eingaben je Code (`name="X"`→`name`, `http://evil.example`→`url_scheme`, `https://u:p@a.example`→`url_credentials`, `https://a.example/?q`→`url_query`, basic ohne Benutzer→`basic_user`, header ohne Name→`header_name`, Pfad `x`→`read_post_paths`, Proxy `ftp://p`→`proxy_scheme`, `http://u:p@p`→`proxy_credentials`) und `assert e.value.code == expected`.
- [ ] **Step 2:** `.venv\Scripts\python -m pytest tests/test_i18n.py tests/test_site.py -q` → FAIL (Modul/Attribut fehlt).
- [ ] **Step 3:** `SiteError` und alle `raise` in `site.py` auf `SiteError(code, message)` umstellen; `i18n.py` anlegen mit den `site.*`-Texten (de: z. B. `site.url_scheme` = „Die Adresse muss mit https:// beginnen (http nur für localhost).“).
- [ ] **Step 4:** ganze Suite → alle grün.
- [ ] **Step 5:** Commit `feat: add error codes and de/en translations`.

### Task 2: Gemeinsame Formularlogik und zweisprachige CLI

**Files:**
- Create: `src/web_vault/forms.py`, `tests/test_forms.py`
- Modify: `src/web_vault/cli.py`, `src/web_vault/i18n.py`, `pyproject.toml` (nichts außer ggf. Imports), `tests/test_cli.py` (nur falls Texte sich ändern; die bestehenden Assertions `"Token"`, `"set-secret"`, `"https"` müssen mit `de` weiter gelten)

**Interfaces:**
- Consumes: `SiteError.code`, `t`, `site_error_text`, `SiteStore`, `execute`.
- Produces (alle in `forms.py`):
  - `MIN_SECRET_LENGTH = 8`
  - `@dataclass(frozen=True) class Preset: key: str; auth: str; read_post_paths: tuple[str, ...]` und `PRESETS: dict[str, Preset]` mit Schlüsseln `jira-dc` (bearer, `("/rest/api/2/search",)`), `jira-cloud` (basic, `("/rest/api/3/search/jql",)`), `confluence`, `github`, `gitlab`, `wrike` (je bearer, `()`). Anzeige-Name `t("preset.<key>")`, Hinweis `t("preset.<key>.hint")`.
  - `class FormError(ValueError)`: `__init__(self, field: str, text: str)`; `field` ∈ `name|url|auth|user|header_name|secret|proxy|ca_file|read_post_paths|description`; `text` übersetzt.
  - `check_secret(secret: str) -> None` → `FormError("secret", t("secret.whitespace"|"secret.newline"|"secret.short", min=8))`, gleiche Reihenfolge/Regeln wie heute `_ask_secret`.
  - `@dataclass class SiteForm: name="", url="", auth="bearer", user="", header_name="", secret="", description="", read_only=False, proxy="", ca_file="", read_post_paths=""` (Pfade: eine Zeile je Pfad; leere Strings → `None`).
  - `apply_preset(form: SiteForm, key: str) -> SiteForm` (setzt `auth`, `read_post_paths`; übrige Felder bleiben).
  - `enabled_fields(auth: str) -> frozenset[str]`: `user` nur bei basic, `header_name` nur bei header.
  - `form_from_site(site: Site) -> SiteForm` (Token leer).
  - `create_site(store: SiteStore, form: SiteForm) -> Site`: Name schon vorhanden → `FormError("name", t("form.exists", name=…))`; dann `check_secret`, dann `Site(...)`; `SiteError` → `FormError(<Feld aus Code>, site_error_text(e))`; speichert.
  - `update_site(store: SiteStore, form: SiteForm) -> Site`: lädt bestehende Seite; leeres `secret` = altes Token, sonst `check_secret`; Name nicht änderbar (bestehender Name wird verwendet); validiert vollständig, bevor gespeichert wird.
  - `replace_secret(store: SiteStore, name: str, secret: str) -> None`.
  - `connection_test(store: SiteStore, name: str) -> tuple[bool, str]`: `asyncio.run(execute(site, "GET", "/"))`; ok = `200 <= status < 400`; Text `t("test.status", status=…)` plus `t("test.note", note=…)` falls `note`.
- CLI: `PRESETS`/`_ask_secret`/Fehlertexte kommen aus `forms`/`i18n`; `--preset` nutzt weiter nur `read_post_paths` (CLI-`--auth` bleibt Pflicht). Alle Ausgaben über `t()`.

- [ ] **Step 1: Tests in `test_forms.py`** (mit `SiteStore(fake_keyring)`):
  - `test_check_secret_rejects` parametrisiert `["short", " lead-123456", "trail-123456 ", "a\nb-1234567", "trail-123456\n"]` → `FormError` mit `field == "secret"`.
  - `test_create_site_saves` (bearer, Token gesetzt) und `test_create_site_rejects_existing_name` (`field == "name"`, Original unverändert).
  - `test_create_invalid_url_maps_to_field` (`http://evil.example` → `field == "url"`, nichts gespeichert).
  - `test_update_empty_secret_keeps_old` (Beschreibung geändert, Token bleibt).
  - `test_update_invalid_leaves_site_untouched` (Anmeldeart basic ohne Benutzer, leeres Token → `FormError("user")`; `store.get` liefert alte Seite inkl. altem Token).
  - `test_update_cannot_rename` (Form mit anderem Namen → gespeichert unter altem Namen, kein neuer Eintrag).
  - `test_apply_preset_jira_cloud` (auth `basic`, Pfade `/rest/api/3/search/jql`) und `test_enabled_fields`.
  - `test_form_from_site_has_no_secret`.
  - `test_connection_test_unreachable` (monkeypatch `forms.execute` → `WebResult(0, {}, "", False, "connect failed")`) → `(False, text)` mit `"0"` und Hinweis im Text.
  - `test_no_secret_in_error_texts`: Token `tok-SECRET-123456` bei ungültiger URL → Token nicht in `str(e)`.
- [ ] **Step 2:** Tests laufen → FAIL.
- [ ] **Step 3:** `forms.py` implementieren, Texte in `i18n.py` ergänzen, `cli.py` darauf umstellen; zusätzlich CLI-Test `test_cli_english` (`WEB_VAULT_LANG=en`, ungültiges Token → englische Meldung mit `token`).
- [ ] **Step 4:** ganze Suite grün.
- [ ] **Step 5:** Commit `refactor: share form logic between CLI and GUI`.

### Task 3: `purge`, `python -m web_vault`

**Files:**
- Modify: `src/web_vault/store.py`, `src/web_vault/cli.py`, `src/web_vault/i18n.py`
- Create: `src/web_vault/__main__.py`
- Test: `tests/test_store.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `SiteStore.purge() -> int` (entfernt alle Einträge aus dem Index – fehlende ignoriert – und den Index; gibt Anzahl der Index-Namen zurück); CLI `purge [--yes]` (ohne `--yes` Rückfrage per `input_fn`, Vorgabe Nein; `main(..., input_fn=input)` als neuer Parameter); CLI `gui` (ruft `web_vault.gui.run_gui()`, lazy import wie `serve`); `__main__.py` ruft `sys.exit(cli.main())`.

- [ ] **Step 1:** Tests: `test_purge_removes_all`, `test_purge_with_dangling_index` (Index-Name ohne Eintrag → kein Fehler, `names() == []`, Index-Schlüssel weg), `test_cli_purge_requires_confirmation` (Antwort `""` → nichts gelöscht), `test_cli_purge_yes`, `test_module_entrypoint` (`subprocess.run([sys.executable, "-m", "web_vault", "--help"])` → returncode 0).
- [ ] **Step 2:** FAIL. **Step 3:** implementieren. **Step 4:** Suite grün.
- [ ] **Step 5:** Commit `feat: add purge command and python -m entry point`.

### Task 4: Verwaltungsfenster

**Files:**
- Create: `src/web_vault/gui.py`, `tests/test_gui.py`
- Modify: `src/web_vault/i18n.py`

**Interfaces:**
- Consumes: alles aus `forms` (Task 2), `SiteStore`.
- Produces: `run_gui(store: SiteStore | None = None) -> None`; `class MainWindow` mit `__init__(self, root: tk.Tk, store: SiteStore)`, `refresh() -> None`, `tree: ttk.Treeview` (Spalten Name, Adresse aus `public_view()["base_url"]`, Anmeldung, Nur lesen); `class SiteDialog(tk.Toplevel)` mit `__init__(self, parent, store, site: Site | None)` (None = neu), `submit() -> bool`; `make_secret_entry(parent) -> ttk.Entry`.

Verhalten (Layout und Texte laut Spec, Abschnitt „Verwaltungsfenster“):
- Buttons Neu, Bearbeiten, Token ersetzen, Testen, Entfernen; Bearbeiten/Token/Testen/Entfernen nur bei Auswahl aktiv; Doppelklick = Bearbeiten.
- `SiteDialog`: Vorlage-Combobox (erste Option „keine“) ruft `apply_preset` und zeigt Hinweis; Radiobuttons Anmeldeart schalten Felder nach `enabled_fields`; „Erweitert“ einklappbar (Proxy, CA-Datei mit `filedialog.askopenfilename`, Lese-POST-Pfade als `tk.Text`); Name-Feld beim Bearbeiten `state="disabled"`; `submit()` ruft `create_site`/`update_site`, bei `FormError` Text rot unter dem Dialog und Fokus auf `field`, Dialog bleibt offen; Erfolg → Token-Feld leeren, schließen, `refresh()`.
- `make_secret_entry`: `ttk.Entry(show="●", exportselection=False)`, `<<Copy>>` und `<<Cut>>` → `"break"`; kein Anzeigen-Knopf.
- Testen: `threading.Thread` ruft `connection_test`, Ergebnis per `root.after` in `messagebox` (Info bei ok, Warnung sonst); Testen-Button während des Laufs deaktiviert.
- Entfernen: `messagebox.askyesno(..., default="no")`.
- `run_gui` setzt Fenstertitel `web-vault`, Mindestgröße, ruft `mainloop()`.

- [ ] **Step 1:** Tests (überspringen mit `pytest.skip`, wenn `tk.Tk()` `TclError` wirft): `test_main_window_lists_sites` (zwei Seiten → zwei Zeilen), `test_dialog_new_saves` (Felder per Widget-Variablen setzen, `submit()` → True, Seite im Store), `test_dialog_error_keeps_open` (ungültige URL → `submit()` False, Fehlerlabel nicht leer, nichts gespeichert), `test_secret_entry_blocks_copy` (`entry.event_generate("<<Copy>>")` → `clipboard_get` enthält das Token nicht bzw. wirft `TclError`), `test_edit_dialog_name_disabled_and_secret_empty`.
- [ ] **Step 2:** FAIL. **Step 3:** implementieren. **Step 4:** Suite grün; manuell `.venv\Scripts\python -m web_vault gui` mit `WEB_VAULT_LANG=en` und `de` je einmal öffnen (Screenshot nicht nötig).
- [ ] **Step 5:** Commit `feat: add site manager window`.

### Task 5: Gebündelte Python-Distribution

**Files:**
- Create: `installer/build.ps1`, `installer/requirements.in`, `installer/requirements.txt`
- Modify: `scripts/smoke_stdio.py`, `pyproject.toml` (`pip-tools` in `dev`), `.gitignore` (`build/`, `dist/`)

**Interfaces:**
- Produces: `installer\build.ps1 [-SkipInstaller]` → `build\app\python\` (relokierbares Python mit Paket) und, ohne `-SkipInstaller`, `dist\web-vault-setup-<version>.exe`. `scripts/smoke_stdio.py [COMMAND ARGS...]` (ohne Argumente wie bisher venv-`web-vault.exe serve`).

- [ ] **Step 1: Basis prüfen (Spike, Ergebnis im Commit-Text festhalten).** Neueste 3.14.x des NuGet-Pakets `python` laden (`https://www.nuget.org/api/v2/package/python/<ver>`), entpacken, `tools\python.exe -c "import tkinter; tkinter.Tk().destroy()"` und Existenz `tools\pythonw.exe` prüfen.
  Entscheidungsregel: beides ok → NuGet als Basis. Sonst: offiziellen Installer `python-<ver>-amd64.exe /layout <dir> /quiet` laden und `core.msi`, `exe.msi`, `lib.msi`, `tcltk.msi` per `msiexec /a <msi> TARGETDIR=<build\app\python> /qn` extrahieren (keine Registrierung im System); die extrahierten `.msi`-Kopien aus dem Ziel löschen.
- [ ] **Step 2:** `installer/requirements.in` = Laufzeit-Abhängigkeiten aus `pyproject.toml`; `pip-compile --generate-hashes -o installer/requirements.txt installer/requirements.in` mit Python 3.14.
- [ ] **Step 3:** `build.ps1`: Version aus `pyproject.toml`; Basis laden, **SHA256 gegen fest eingetragenen Wert prüfen** (Abbruch bei Abweichung); nach `build\app\python` kopieren; `python -m ensurepip` falls nötig; `python -m pip install --require-hashes --only-binary=:all: -r installer\requirements.txt`; `python -m pip install --no-deps .`; pip wieder entfernen (`pip uninstall -y pip`); `LICENSE`, `README.md`, `README.de.md` nach `build\app\`; `iscc` aufrufen (`/DAppVersion=<version>`), außer `-SkipInstaller`. `$ErrorActionPreference = "Stop"`, jeder native Aufruf mit Exit-Code-Prüfung.
- [ ] **Step 4:** `smoke_stdio.py` auf optionale Argumente umstellen; dann `powershell -File installer\build.ps1 -SkipInstaller` und `.venv\Scripts\python scripts\smoke_stdio.py build\app\python\python.exe -m web_vault serve` → `OK`; `build\app\python\python.exe -c "import tkinter, web_vault.gui"` → Exit 0.
- [ ] **Step 5:** Commit `build: bundle official Python with the package`.

### Task 6: Inno-Setup-Skript

Voraussetzung lokal: Inno Setup 6. Ist `iscc` nicht vorhanden, Wolfgang bitten, es selbst zu installieren (`winget install JRSoftware.InnoSetup`); nicht selbst installieren.

**Files:**
- Create: `installer/web-vault.iss`

**Interfaces:**
- Consumes: `build\app\` aus Task 5, `/DAppVersion`.
- Produces: Setup mit fester `AppId` (neue GUID, nie ändern), `DefaultDirName={localappdata}\Programs\web-vault-mcp`, `PrivilegesRequired=lowest`, `ArchitecturesAllowed=x64compatible`, Sprachen `english` (Default.isl) und `german` (German.isl), `LicenseFile=..\LICENSE`, `OutputBaseFilename=web-vault-setup-{#AppVersion}`.

Inhalt:
- `[Files]`: `build\app\*` rekursiv.
- `[Icons]`: Startmenü „web-vault“ → `{app}\python\pythonw.exe`, Parameter `-m web_vault gui`; Deinstallieren-Eintrag. Texte über `[CustomMessages]` de/en.
- `[Tasks]`: `claudecode` („In Claude Code eintragen“ / „Register with Claude Code“), `Check: ClaudeFound` (`Exec('cmd.exe', '/c where claude', …)` = 0), standardmäßig angehakt.
- `[Code]` `CurStepChanged(ssPostInstall)`, wenn Task gewählt: `cmd.exe /c claude mcp remove --scope user web-vault` (Ergebnis ignorieren), dann `cmd.exe /c claude mcp add --scope user web-vault -- "<app>\python\python.exe" -m web_vault serve`; Exit ≠ 0 → `MsgBox` mit genau diesem Befehl zum Selbstausführen, Installation trotzdem erfolgreich.
- Letzte Seite: Hinweistext auf Berechtigungen (README-Abschnitt „Permissions“/„Berechtigungen“ mit GitHub-Link); `[Run]` `postinstall` „web-vault öffnen“ (`pythonw.exe -m web_vault gui`, angehakt, `nowait`).
- `[Code]` `CurUninstallStepChanged(usUninstall)`: `MsgBox(<Frage „Auch alle gespeicherten Seiten und Token löschen?“>, mbConfirmation, MB_YESNO or MB_DEFBUTTON2)`; Ja → `{app}\python\python.exe -m web_vault purge --yes` (`SW_HIDE`, warten). Immer: `cmd.exe /c claude mcp remove --scope user web-vault` (Fehler ignorieren). Beides vor dem Löschen der Dateien (usUninstall).

- [ ] **Step 1:** `powershell -File installer\build.ps1` → `dist\web-vault-setup-0.2.0.exe` existiert.
- [ ] **Step 2:** Stille Testinstallation in ein Temp-Verzeichnis **ohne** Claude-Eintrag: `dist\web-vault-setup-0.2.0.exe /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /DIR="<tmp>\web vault ü" /TASKS=""` → `<tmp>\web vault ü\python\python.exe -m web_vault --help` Exit 0; Smoke wie Task 5 gegen diesen Pfad → `OK`; Deinstallation `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES` (Lösch-Frage → Vorgabe Nein greift) → Verzeichnis weg, `web-vault list` (venv) zeigt dieselben Seiten wie vorher.
- [ ] **Step 3:** Commit `build: add Inno Setup installer`.

### Task 7: Release-Workflow

**Files:**
- Create: `.github/workflows/release.yml`

**Interfaces:**
- Consumes: `installer\build.ps1`, `scripts/smoke_stdio.py`.

Ablauf auf `windows-latest`, Trigger `push: tags: ["v*"]` und `workflow_dispatch` (dann ohne Release, nur Artefakt):
1. `actions/setup-python` 3.14, `pip install -e .[dev]`, `pytest -q`.
2. Prüfen, dass Tag == `v` + Version aus `pyproject.toml` (sonst Abbruch).
3. `iscc` vorhanden? sonst `choco install innosetup -y`.
4. `installer\build.ps1`.
5. Stille Installation nach `$env:RUNNER_TEMP\Jörg Müller\web-vault` mit `/TASKS=""`; Smoke (`smoke_stdio.py <pfad>\python\python.exe -m web_vault serve`) mit `PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`; `python.exe -c "import tkinter"`.
6. SHA256 der Setup-Datei in `web-vault-setup-<version>.exe.sha256`.
7. Bei Tag: `softprops/action-gh-release` (Version per Commit-SHA pinnen) mit beiden Dateien; `permissions: contents: write` nur für diesen Job.

- [ ] **Step 1:** Workflow schreiben; `workflow_dispatch` nach dem Push auf den Branch einmal starten (`gh workflow run release.yml --ref feat/installer-gui`) und mit `gh run watch` verfolgen → grün, Artefakt vorhanden. (Push des Branches vorher mit Wolfgang abstimmen.)
- [ ] **Step 2:** Commit `ci: build and publish installer on tags`.

### Task 8: Lizenz, README, Version

**Files:**
- Create: `LICENSE` (MIT, „Copyright (c) 2026 Wolfgang Kozian“), `README.de.md`
- Modify: `README.md`, `pyproject.toml` (`version = "0.2.0"`, `license = "MIT"`)

- [ ] **Step 1:** `README.de.md` = bisherige README, ergänzt um: Installation per Setup (Download aus Releases, SmartScreen-Hinweis „Weitere Informationen → Trotzdem ausführen“, solange unsigniert), Verwaltungsfenster, `purge`, Deinstallation; venv-Weg als „Entwicklung“. „Wolfgangs eigene Schritte“ → „deine eigenen Schritte“. MCP-Befehl für Setup-Installation: `"%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe" -m web_vault serve`.
- [ ] **Step 2:** `README.md` = englische Fassung desselben Inhalts; beide verlinken sich oben gegenseitig; Abschnittsanker für „Permissions“/„Berechtigungen“ passend zum Link im Setup (Task 6).
- [ ] **Step 3:** Suite grün; Commit `docs: add MIT license and English README`.

### Task 9: Abnahme durch Wolfgang (manuell, nicht automatisierbar)

- [ ] Setup auf seinem Rechner installieren (mit Claude-Eintrag), Seite im Fenster anlegen, Testen-Knopf, in Claude Code `list_sites`/`web_read` nutzen.
- [ ] Deinstallation einmal mit „Nein“, Neuinstallation, Deinstallation mit „Ja“ → `cmdkey /list` zeigt keine `web-vault-mcp`-Einträge mehr (selbst prüfen, nicht über Claude).
- [ ] Wenn möglich auf einem Rechner/VM ohne Python wiederholen.
