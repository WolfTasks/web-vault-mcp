# Container-Modus – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** web-vault bekommt einen optionalen Container-Modus: ein Windows-Hintergrunddienst mit streamable-HTTP-MCP-Server auf `127.0.0.1` und eigenem Reverse-SSH-Tunnel nach WSL, eingerichtet und entfernt über einen Assistenten im Verwaltungsfenster.

**Architecture:** Neues Paket `src/web_vault/container/` mit kleinen, einzeln testbaren Modulen: Einstellungen und Schlüssel, HTTP-App, `wsl.exe`-Hülle, SSH-Schlüssel, Tunnel-Wächter, Dienst, Einrichtung/Entfernen. Alles, was `wsl.exe`, `ssh.exe`, Registry oder Uhr berührt, wird injiziert und in Tests ersetzt. `gui.py` bekommt nur einen Dialog und eine Statuszeile darüber. `create_server()` und `serve` (stdio) bleiben unverändert.

**Tech Stack:** Python ≥3.12, `mcp` 2.3 (`MCPServer.streamable_http_app`, `TransportSecuritySettings`), `starlette`/`uvicorn` (über `mcp`), `keyring`, `winreg`, tkinter/ttk; Tests `pytest`, Client-Seite mit `httpx2` aus `mcp`.

**Spec:** `docs/superpowers/specs/2026-12-18-container-modus-design.md`

## Global Constraints

- stdio-Anbindung, `web-vault serve`, `create_server()` und der Installer-Eintrag `claude mcp add … serve` bleiben unverändert. Alle bestehenden Tests bleiben grün (Tests laufen mit `WEB_VAULT_LANG=de`).
- Kein Schritt braucht Adminrechte oder `sudo`; keine `.ps1`-Dateien.
- Server lauscht nur auf `127.0.0.1`. Standardport `8765`, einstellbar.
- Tokens, Verbindungsschlüssel, SSH-Schlüssel und `Authorization`-Header erscheinen nie in Log, Fehlermeldung, Fenster, Kommandozeile eines Windows-Prozesses oder Repo.
- Keyring: Dienst `web-vault-mcp`; Verbindungsschlüssel unter Benutzername `__container_key__` (kollidiert nicht mit Seitennamen `^[a-z0-9][a-z0-9-]{0,63}$` und nicht mit `__index__`).
- Dateien unter `%LOCALAPPDATA%\web-vault-mcp\`: `container.json` (Einstellungen, keine Geheimnisse), `container-state.json` (Dienstzustand), `container.log` (rotierend 1 MB × 3), `ssh\id_ed25519[.pub]`, `ssh\known_hosts`.
- Proxy-Gerät heißt `web-vault`; MCP-Eintrag im Container heißt `web-vault`, `--scope user`; Kommentar der `authorized_keys`-Zeile ist `web-vault`; Autostart-Wert `web-vault-container` unter `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
- Der Dienst startet WSL nie selbst.
- Alle neuen Texte über `i18n.py`, Deutsch und Englisch mit denselben Schlüsseln.
- Repo-Konventionen: Arbeit auf Branch `feat/container-modus` (abgezweigt von `docs/container-zugriff`); Conventional Commits mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; nur explizite Pfade stagen; keine firmenspezifischen Namen in Repo-Dateien.

## Review Focus

1. WSL wurde neu gestartet, die IP ist eine andere → der Wächter holt die neue IP und verbindet, ohne Host-Key-Fehler (`HostKeyAlias`) (Test in Task 5).
2. Port 8765 ist in WSL schon belegt (z. B. Rest eines alten Tunnels) → Zustand `port_in_use`, kein schnelles Endlos-Neustarten, Meldung im Fenster (Tests in Task 5 und 7).
3. Einrichten wird zweimal hintereinander ausgeführt → genau eine `authorized_keys`-Zeile, ein Proxy-Gerät, ein MCP-Eintrag, gleicher Verbindungsschlüssel (Test in Task 7).
4. Container-Benutzer hat ein Home, in dem `claude` nur über die Login-Shell im PATH ist → Aufruf über `su - <Benutzer> -c` findet es (Test der Befehlszeile in Task 7).
5. `wsl -l -q` liefert UTF-16 mit NUL-Bytes und `\r\n` → Distributionsnamen sauber erkannt (Test in Task 3).

## Dateistruktur

| Datei | Verantwortung |
|---|---|
| `src/web_vault/container/__init__.py` | leer |
| `container/config.py` | Pfade, `ContainerConfig` laden/speichern, Verbindungsschlüssel im Keyring |
| `container/http_app.py` | Starlette-App: `/ok`, Bearer-Prüfung, Host/Origin-Prüfung, `/mcp` |
| `container/wsl.py` | dünne Hülle um `wsl.exe` mit Zeitlimit und Dekodierung |
| `container/sshkey.py` | Schlüssel erzeugen, `authorized_keys`-Text bearbeiten |
| `container/tunnel.py` | ssh-Befehlszeile, stderr → Zustand, Backoff, `TunnelGuard` |
| `container/service.py` | Dienst: Server-Thread + Wächter, Zustandsdatei, Log, Stoppen |
| `container/autostart.py` | Run-Wert setzen/lesen/löschen (`winreg`, injizierbar) |
| `container/setup.py` | Prüfungen, Einrichten, Entfernen, Abschlusstest |
| `src/web_vault/cli.py` (ändern) | Befehl `container` mit `run`/`stop`/`status` |
| `src/web_vault/gui.py` (ändern) | Statuszeile, Schaltfläche, `ContainerDialog` |
| `src/web_vault/i18n.py` (ändern) | Texte `container.*` |
| `installer/web-vault.iss` (ändern) | Deinstallieren: Dienst stoppen, Run-Wert löschen, Hinweis |
| `README.md`, `README.de.md`, `docs/firmenrechner-container-modus-test.md` | Doku, manuelle Checkliste |
| `tests/container/test_*.py` | Tests je Modul |

---

### Task 1: Einstellungen, Pfade, Verbindungsschlüssel

**Files:** Create `src/web_vault/container/__init__.py`, `src/web_vault/container/config.py`; Test `tests/container/__init__.py`, `tests/container/test_config.py`

**Interfaces:**
- Produces:
  - `app_dir() -> Path` (`%LOCALAPPDATA%\web-vault-mcp`, gleiche Logik wie `audit.py:15`)
  - `@dataclass ContainerConfig(distro: str, container: str, container_user: str, wsl_user: str, port: int = 8765)`
  - `load_config(path: Path | None = None) -> ContainerConfig | None`, `save_config(cfg, path=None) -> None`, `delete_config(path=None) -> None`
  - `KEY_NAME = "__container_key__"`; `get_or_create_key(backend=None) -> str`, `get_key(backend=None) -> str | None`, `delete_key(backend=None) -> None`

- [ ] **Step 1: Tests schreiben**
  - `test_config_roundtrip(tmp_path)`: speichern, laden → gleich; Datei enthält kein Feld mit „key“.
  - `test_load_missing_returns_none(tmp_path)`; `test_load_corrupt_returns_none(tmp_path)` (ungültiges JSON).
  - `test_key_created_once(fake_keyring)`: zweimal `get_or_create_key` → gleicher Wert, `len >= 40`.
  - `test_key_not_in_site_index(fake_keyring)`: nach Erzeugen ist `SiteStore(fake_keyring).names() == []`.
  - `test_delete_key_missing_is_ok(fake_keyring)`.
- [ ] **Step 2:** `pytest tests/container/test_config.py -v` → FAIL (Modul fehlt)
- [ ] **Step 3:** Implementieren. Schlüssel: `secrets.token_urlsafe(32)`. Laden validiert `port` als int 1024–65535, sonst `None`.
- [ ] **Step 4:** `pytest tests/container/test_config.py -v` → PASS
- [ ] **Step 5:** Commit `feat(container): settings file and connection key`

### Task 2: HTTP-App mit Bearer, Host-Prüfung und `/ok`

**Files:** Create `src/web_vault/container/http_app.py`; Test `tests/container/test_http_app.py`

**Interfaces:**
- Consumes: `web_vault.server.create_server`
- Produces: `build_app(server: MCPServer, key: str, port: int) -> Starlette`

- [ ] **Step 1: Tests schreiben** (Starlette `TestClient` mit `base_url="http://127.0.0.1:8765"`, `with`-Block für Lifespan)
  - `test_ok_without_key`: `GET /ok` → 200, Text `web-vault ok`.
  - `test_mcp_without_key_401`, `test_mcp_wrong_key_401`: Antworttext enthält den Schlüssel nicht.
  - `test_mcp_wrong_host_403`: richtiger Schlüssel, Header `Host: 172.20.0.5:8765` → 403.
  - `test_localhost_host_allowed`: `Host: localhost:8765`, richtiger Schlüssel, POST `initialize` → nicht 401/403.
  - `test_foreign_origin_403`: `Origin: http://evil.example` → 403.
  - `test_list_sites_over_http` (async): uvicorn in einem Thread auf freiem Port starten (`build_app` mit diesem Port), `mcp.Client` über `streamable_http_client(url, http_client=httpx2.AsyncClient(headers={"Authorization": f"Bearer {key}"}))` (siehe `mcp/client/client.py:288` für akzeptierte Typen), `list_sites` → enthält die Seite aus `fake_keyring`.
- [ ] **Step 2:** `pytest tests/container/test_http_app.py -v` → FAIL
- [ ] **Step 3:** Implementieren: `server.streamable_http_app(streamable_http_path="/mcp", host="127.0.0.1", transport_security=TransportSecuritySettings(allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"], allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"]))`; Route `/ok` davor; reine ASGI-Middleware, die für Pfade unter `/mcp` den Header mit `hmac.compare_digest` prüft und sonst 401 `{"error":"unauthorized"}` liefert. Lifespan der inneren App muss erhalten bleiben.
- [ ] **Step 4:** `pytest tests/container/test_http_app.py -v` → PASS
- [ ] **Step 5:** Commit `feat(container): HTTP app with bearer and host checks`

### Task 3: `wsl.exe`-Hülle

**Files:** Create `src/web_vault/container/wsl.py`; Test `tests/container/test_wsl.py`

**Interfaces:**
- Produces:
  - `@dataclass Result(code: int, out: str, err: str)`; `ok` Property `code == 0`
  - `class Wsl(runner=subprocess.run, exe="wsl.exe")`:
    `distros() -> list[str]`, `running() -> list[str]`,
    `sh(distro: str, script: str, *, stdin: str | None = None, timeout: float = 30) -> Result` (führt `wsl.exe -d <distro> -- sh -c <script>` aus; Geheimnisse nur über `stdin`)
  - `class FakeWsl` in `tests/container/fakes.py`: Antworten je Skript-Muster (Regex → `Result`), protokolliert Aufrufe samt stdin.

- [ ] **Step 1: Tests**: `test_distros_utf16` (Bytes `"U\0b\0u\0n\0t\0u\0\r\0\n\0"` → `["Ubuntu"]`), `test_running_empty`, `test_sh_passes_stdin_not_argv` (Runner-Stub: Geheimnis steht in `input`, nicht in `args`), `test_timeout_gives_result_code_124`, `test_creationflags_no_window` (`CREATE_NO_WINDOW` gesetzt).
- [ ] **Step 2:** FAIL
- [ ] **Step 3:** Implementieren. `distros/running` über `-l -q` bzw. `-l --running -q`, Ausgabe als Bytes, UTF-16-LE wenn NUL-Bytes vorkommen, sonst UTF-8. `sh` dekodiert UTF-8 mit `errors="replace"`. Zeitüberschreitung → `Result(124, "", "timeout")`.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `feat(container): wsl.exe wrapper`

### Task 4: SSH-Schlüssel und `authorized_keys`

**Files:** Create `src/web_vault/container/sshkey.py`; Test `tests/container/test_sshkey.py`

**Interfaces:**
- Produces: `key_paths(base: Path) -> tuple[Path, Path]` (privat, `.pub`); `ensure_key(base: Path, runner=subprocess.run) -> str` (öffentlicher Schlüssel, erzeugt mit `ssh-keygen -t ed25519 -N "" -C web-vault -f <privat> -q` nur wenn fehlend); `authorized_line(pub: str, port: int) -> str`; `merge_authorized(text: str, line: str) -> str`; `strip_authorized(text: str) -> str`

- [ ] **Step 1: Tests**
  - `test_authorized_line`: `'restrict,port-forwarding,permitlisten="127.0.0.1:8765" ssh-ed25519 AAAA… web-vault'` (Kommentar wird auf `web-vault` gesetzt, egal was im `.pub` steht).
  - `test_merge_replaces_existing_web_vault_line` (zweimal mergen → eine Zeile), `test_merge_keeps_other_lines_and_trailing_newline`, `test_strip_removes_only_web_vault`.
  - `test_ensure_key_runs_keygen_once(tmp_path)` mit Runner-Stub, der die Dateien anlegt.
- [ ] **Step 2:** FAIL · **Step 3:** Implementieren · **Step 4:** PASS
- [ ] **Step 5:** Commit `feat(container): dedicated ssh key and authorized_keys line`

### Task 5: Tunnel-Wächter

**Files:** Create `src/web_vault/container/tunnel.py`; Test `tests/container/test_tunnel.py`

**Interfaces:**
- Consumes: `ContainerConfig`, `Wsl`, `key_paths`
- Produces:
  - `TunnelState = Literal["connecting", "connected", "wsl_stopped", "refused", "port_in_use", "key_rejected", "host_key_changed", "stopped"]`
  - `ssh_command(cfg: ContainerConfig, ip: str, key: Path, known_hosts: Path) -> list[str]`
  - `classify(stderr: str) -> TunnelState`
  - `class Backoff(start=2.0, cap=60.0, reset_after=60.0)`: `next_delay(connected_for: float) -> float`
  - `class TunnelGuard(cfg, wsl, key, known_hosts, *, popen=subprocess.Popen, sleep=time.sleep, clock=time.monotonic, on_state: Callable[[TunnelState, str], None])`: `run()` blockiert bis `stop()`; `stop()` beendet ssh.

- [ ] **Step 1: Tests**
  - `test_ssh_command`: enthält genau `-N`, `-T`, `-R 127.0.0.1:8765:127.0.0.1:8765`, `-i <key>`, `-o IdentitiesOnly=yes`, `BatchMode=yes`, `ExitOnForwardFailure=yes`, `ServerAliveInterval=15`, `ServerAliveCountMax=3`, `StrictHostKeyChecking=accept-new`, `UserKnownHostsFile=<known_hosts>`, `HostKeyAlias=web-vault-wsl`, Ziel `user@172.20.1.2` als letztes Element.
  - `test_classify`: `"remote port forwarding failed for listen port 8765"` → `port_in_use`; `"Permission denied (publickey"` → `key_rejected`; `"Connection refused"` / `"Connection timed out"` → `refused`; `"REMOTE HOST IDENTIFICATION HAS CHANGED"` → `host_key_changed`.
  - `test_backoff`: 2, 4, 8, …, 60, 60; nach `connected_for=61` wieder 2.
  - `test_guard_waits_when_wsl_stopped`: `FakeWsl.running()` leer → Zustand `wsl_stopped`, kein `popen`-Aufruf, `sleep` aufgerufen.
  - `test_guard_refreshes_ip_each_attempt` (Review Focus 1): zwei Versuche mit verschiedenen IPs aus `hostname -I` → zwei Befehle mit verschiedenen Zielen, gleicher `HostKeyAlias`.
  - `test_guard_port_in_use_backs_off` (Review Focus 2): Fake-Prozess endet sofort mit stderr `port_in_use` → Zustand gemeldet, nächste Pause ≥ vorige.
  - `test_guard_connected_state`: Fake-Prozess läuft weiter → nach `connect_grace` (2 s Fake-Uhr) Zustand `connected`.
  - `test_stop_terminates_ssh`.
- [ ] **Step 2:** FAIL
- [ ] **Step 3:** Implementieren. `connected` gilt, wenn ssh nach 2 s noch läuft (ExitOnForwardFailure beendet ihn sonst). stderr in einem Lesethread sammeln, auf 2000 Zeichen kürzen. Prozess mit `CREATE_NO_WINDOW` starten. IP = erste Adresse aus `hostname -I`.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `feat(container): tunnel guard with reconnect`

### Task 6: Dienst und CLI-Befehl `container`

**Files:** Create `src/web_vault/container/service.py`, `src/web_vault/container/autostart.py`; Modify `src/web_vault/cli.py`; Test `tests/container/test_service.py`, `tests/container/test_autostart.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 3, 5
- Produces:
  - `@dataclass ServiceState(pid: int, tunnel: TunnelState, detail: str, port: int, updated: float)`; `write_state(state, path=None)`, `read_state(path=None) -> ServiceState | None`
  - `run_service(*, config_path=None, backend=None, wsl=None) -> int` (blockiert; Exit 2, wenn keine Einstellungen; Exit 3, wenn Port unter Windows belegt)
  - `stop_service(path=None, kill=_taskkill) -> bool` (`taskkill /PID <pid> /T /F`, löscht Zustandsdatei)
  - `status() -> ServiceState | None` (Zustand nur, wenn `pid` lebt)
  - `autostart.enable(command: str, reg=winreg)`, `disable(reg=winreg)`, `is_enabled(reg=winreg) -> bool`, `service_command() -> str` (`"<sys.prefix>\pythonw.exe" -m web_vault container run`)
  - CLI: `web-vault container [run|stop|status]`, ohne Unterbefehl = `run`

- [ ] **Step 1: Tests**
  - `test_state_roundtrip`, `test_status_none_when_pid_dead`.
  - `test_run_without_config_exits_2`; `test_run_port_busy_exits_3` (Port vorher mit eigenem Socket belegen); beide schreiben eine Zeile ins Log und keinen Schlüssel.
  - `test_stop_calls_taskkill_tree` (Kill-Stub bekommt `/T /F` und die PID).
  - `test_autostart_enable_disable` mit Fake-`winreg` (Dict-basiert).
  - `test_cli_container_status_prints_state` und `test_cli_serve_unchanged` in `tests/test_cli.py`.
  - `test_log_has_no_key`: Dienst mit Fake-Wächter starten, Logdatei enthält den Schlüssel nicht.
- [ ] **Step 2:** FAIL
- [ ] **Step 3:** Implementieren. `run_service`: Port mit Test-Socket prüfen, `uvicorn.Server(Config(build_app(...), host="127.0.0.1", port=cfg.port, log_config=None))` in Thread, `TunnelGuard` im Hauptthread, `on_state` schreibt `container-state.json`. Log: `logging.handlers.RotatingFileHandler(maxBytes=1_000_000, backupCount=3)`. Beim Beenden Wächter stoppen, Zustandsdatei löschen.
- [ ] **Step 4:** `pytest tests/container tests/test_cli.py -v` → PASS
- [ ] **Step 5:** Commit `feat(container): background service and container command`

### Task 7: Prüfungen, Einrichten, Entfernen

**Files:** Create `src/web_vault/container/setup.py`; Test `tests/container/test_setup.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4, 6
- Produces:
  - `@dataclass Check(id: str, ok: bool, hint_key: str = "", hint_command: str = "")` — `id` ∈ `ssh_exe, distro_running, sshd, incus, container, claude, port_windows, port_wsl`
  - `list_containers(wsl, distro) -> list[str]`; `default_user(wsl, distro, container) -> str` (`getent passwd 1000`)
  - `run_checks(wsl, cfg: ContainerConfig, *, which=shutil.which) -> list[Check]`
  - `@dataclass StepResult(step: str, ok: bool, message: str)`
  - `set_up(wsl, cfg, *, backend=None, runner=subprocess.run, reg=winreg, start=_start_service, probe=...) -> list[StepResult]` (stoppt beim ersten Fehler)
  - `remove(wsl, cfg, *, backend=None, reg=winreg, stop=stop_service) -> list[StepResult]` (überspringt WSL-Schritte, wenn Distro nicht läuft)
  - `final_probe(wsl, cfg) -> StepResult` (`/ok` → 200, `/mcp` ohne Schlüssel → 401; `curl`, sonst `python3`)

- [ ] **Step 1: Tests** (mit `FakeWsl`)
  - `test_checks_sshd_missing_gives_hint`: `systemctl is-active ssh` und `sshd` ≠ `active` → `Check("sshd", False, "container.hint.sshd")`.
  - `test_checks_all_ok`.
  - `test_wsl_user_from_whoami`.
  - `test_setup_order`: Schritte `key, authorized_keys, connection_key, proxy_device, mcp_add, save_config, autostart, start, probe`.
  - `test_setup_twice_idempotent` (Review Focus 3): `authorized_keys` im Fake-Dateisystem genau eine `web-vault`-Zeile; Proxy: `device remove` vor `device add`; MCP: `remove` vor `add`; Schlüssel gleich.
  - `test_mcp_add_command` (Review Focus 4): Das Skript ist `incus exec <CT> -- su - <user> -c '<inner>'`, wobei `<inner>` = `claude mcp remove --scope user web-vault >/dev/null 2>&1; read -r k; claude mcp add --transport http --scope user web-vault http://127.0.0.1:8765/mcp --header "Authorization: Bearer $k"` ist (`incus exec` reicht stdin durch). Der Schlüssel steht nur im `stdin` des Aufrufs, nicht im Skript.
  - `test_proxy_device_command`: `incus config device add <CT> web-vault proxy listen=tcp:127.0.0.1:8765 connect=tcp:127.0.0.1:8765 bind=instance`.
  - `test_setup_stops_at_first_error` und Meldung ohne Schlüssel.
  - `test_remove_all_steps` und `test_remove_wsl_stopped_skips`.
  - `test_final_probe_codes`.
- [ ] **Step 2:** FAIL
- [ ] **Step 3:** Implementieren. `authorized_keys` per `wsl.sh` lesen (`cat ~/.ssh/authorized_keys 2>/dev/null`), mit `merge_authorized` ändern, über stdin zurückschreiben (`mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat > ~/.ssh/authorized_keys.tmp && chmod 600 … && mv …`). Anführungszeichen in Skripten mit `shlex.quote`. `start` = `subprocess.Popen([service_command…], creationflags=DETACHED_PROCESS|CREATE_NO_WINDOW)`, danach bis 10 s auf `status()` warten.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `feat(container): checks, setup and removal`

### Task 8: Verwaltungsfenster und Texte

**Files:** Modify `src/web_vault/gui.py`, `src/web_vault/i18n.py`; Test `tests/test_gui.py`, `tests/test_i18n.py`

**Interfaces:**
- Consumes: Task 6 `status`, Task 7 `run_checks`, `set_up`, `remove`, `list_containers`, `default_user`
- Produces: `class ContainerDialog(tk.Toplevel)(parent, wsl, store_backend=None)`; `MainWindow.container_status: ttk.Label`, Schaltfläche `gui.container`

- [ ] **Step 1: Tests**
  - `test_main_window_container_button_and_status` (Status „aus“, wenn `status()` → `None`; Text aus `container.status.off`).
  - `test_status_texts_for_states`: jeder `TunnelState` hat einen Text `container.state.<state>` in beiden Sprachen.
  - `test_dialog_shows_hint_for_failed_check` (FakeWsl ohne sshd → Hinweis und kopierbarer Befehl sichtbar, „Einrichten“ deaktiviert).
  - `test_dialog_setup_enabled_when_all_ok`.
  - `test_i18n_keys_match` deckt die neuen Schlüssel schon ab (bestehender Test).
- [ ] **Step 2:** FAIL
- [ ] **Step 3:** Implementieren nach der Skizze in der Spec (Abschnitt 6): Auswahl Distro, Container, Benutzer, Port; Prüfliste; „Erneut prüfen“, „Einrichten“, „Entfernen“, „Schließen“. Prüfen, Einrichten und Entfernen laufen in einem Thread wie `MainWindow.test` (Queue + `after`-Poll). Hinweisbefehle in schreibgeschütztem `ttk.Entry`, damit kopierbar. Statuszeile alle 5 s aktualisieren. sshd-Hinweis: `sudo apt install openssh-server && sudo systemctl enable --now ssh`.
- [ ] **Step 4:** `pytest tests/test_gui.py tests/test_i18n.py -v` → PASS
- [ ] **Step 5:** Commit `feat(gui): container mode dialog and status`

### Task 9: Installer, Doku, manuelle Checkliste

**Files:** Modify `installer/web-vault.iss`, `README.md`, `README.de.md`; Create `docs/firmenrechner-container-modus-test.md`

- [ ] **Step 1:** `CurUninstallStepChanged` (bei `usUninstall`, vor der Lösch-Frage): `python.exe -m web_vault container stop` (versteckt, Fehler ignorieren), `RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'web-vault-container')`; wenn `%LOCALAPPDATA%\web-vault-mcp\container.json` existiert, Hinweis (neue CustomMessage de/en), dass WSL und Container nicht aufgeräumt wurden und „Container-Modus entfernen“ vorher nötig gewesen wäre, mit den drei Befehlen zum Aufräumen von Hand.
- [ ] **Step 2:** Lokal bauen: `installer/build.ps1` → Setup entsteht ohne Fehler; Installieren und Deinstallieren auf diesem PC ohne Container-Modus ändert nichts am bisherigen Verhalten.
- [ ] **Step 3:** README (en/de): Abschnitt „Container mode (company PCs)“: wofür, Voraussetzungen (sshd in WSL, incus-admin), Assistent, bekannte Grenze (Schlüssel im Container lesbar), Entfernen.
- [ ] **Step 4:** Checkliste für den Firmenrechner nach Spec-Abschnitt „Tests / Manuell“, mit Ergebnis-Vorlage ohne Firmen-, Rechner- oder Benutzernamen.
- [ ] **Step 5:** Ganze Testsuite: `pytest -q` → alles grün. Commit `feat(installer): stop container service on uninstall; docs`

---

## Abdeckung der Spec

| Spec-Abschnitt | Task |
|---|---|
| 1 HTTP-Server (Bearer, Host/Origin, `/ok`, Port, Bestätigung unverändert) | 2, 6 |
| 2 Tunnel-Wächter (Befehl, known_hosts/Alias, WSL-Prüfung, IP, Backoff, Zustände, Beenden) | 5, 6 |
| 3 SSH-Schlüssel | 4, 7 |
| 4 Verbindungsschlüssel und Weg in den Container | 1, 7 |
| 5 Proxy-Gerät | 7 |
| 6 Assistent, Prüfungen, Einrichten, Entfernen | 7, 8 |
| 7 Installer | 9 |
| Protokoll, Sprache | 6, 8 |
| Tests manuell | 9 |
