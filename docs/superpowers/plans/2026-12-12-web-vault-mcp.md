# web-vault-mcp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lokaler MCP-Server (stdio), der Zugangsdaten für Websites im Windows-Anmeldeinformationsspeicher hält und Claude Code nur über benannte Seiten lesen und – nach Server-eigener Bestätigung – schreiben lässt.

**Architecture:** Paket `web_vault` mit klar getrennten Bausteinen: Seiten-Modell + Keyring-Speicher, URL-Bindung, Schwärzen, HTTP-Ausführung, Schreib-Bestätigung + Audit, MCP-Server (FastMCP) und CLI. Der MCP-Server und die CLI sind dünne Schichten über diesen Bausteinen; alle Sicherheitsregeln sitzen in testbaren, reinen Funktionen.

**Tech Stack:** Python ≥ 3.12 (installiert: 3.14), `mcp` (offizielles SDK, FastMCP), `httpx`, `keyring`, `truststore`; Tests: `pytest`, `pytest-asyncio`, `respx`. Build: `hatchling`, venv + pip.

**Spec:** `docs/superpowers/specs/2026-12-12-web-vault-mcp-design.md`

## Global Constraints

- Geheimnisse (`secret`) erscheinen nie in Tool-Antworten, Fehlermeldungen, Logs, Audit-Log oder `web-vault list`.
- Keine Konfigurationsdatei: Seiten-Einträge vollständig im Keyring, Dienst `web-vault-mcp`, Schlüssel = Seitenname, Wert = JSON; Index-Eintrag unter Schlüssel `__index__`.
- `site` ist immer ein konfigurierter Name, nie eine URL.
- Anmeldung nur an Schema+Host+Port von `base_url`; Redirects nur bei gleicher Herkunft, max. 5.
- Gesperrte Anfrage-Header: `Authorization`, `Cookie`, `Proxy-Authorization`, der konfigurierte `header_name`. Erlaubt nur: `Accept`, `Accept-Language`, `Content-Type`, `X-Atlassian-Token`, `X-GitHub-Api-Version`.
- `web_read`: `GET`; `POST` nur auf Pfade in `read_post_paths`. `web_write`: `POST | PUT | PATCH | DELETE`, bei `read_only` ohne Anfrage abgelehnt.
- Jedes `web_write` braucht Bestätigung: MCP-Elicitation, sonst Windows-Dialog (Standard „Nein“), sonst kein Request (fail closed).
- Antwort-Body max. 200 000 Zeichen, sonst gekürzt mit Hinweis; Binärinhalte nur Typ + Größe; `Set-Cookie` und Anmelde-Header nie zurückgeben.
- Audit-Log `%LOCALAPPDATA%\web-vault-mcp\audit.log`: Zeit, Seite, Methode, Pfad, Entscheidung, Status – ohne Bodies und Geheimnisse.
- Abweichung vom Spec (Entscheidung Claude): `uv` ist auf dem Rechner nicht installiert, daher venv + `pip install -e .[dev]`; `uv tool install .` bleibt möglich.
- Repo-Konventionen: Conventional Commits mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; nur explizite Pfade stagen; Arbeit auf Feature-Branch `feat/initial-implementation`, nicht auf `main`.

## Review Focus

1. **Jira mit Entra leitet bei ungültigem/fehlendem Token auf `login.microsoftonline.com` um** → kein Folgen, Antwort mit Status, Ziel-Host und Hinweis „Token ungültig oder abgelaufen – `web-vault set-secret <site>`“. Test in Task 4.
2. **Pfad enthält schon eine Query (`/rest/api/2/search?jql=project=ABC`) und zusätzlich `query`** → beides zusammenführen, nicht ablehnen; Umlaute in JQL korrekt kodiert. Test in Task 2.
3. **Tippfehler im Seitennamen** → Fehlermeldung nennt die vorhandenen Namen, statt nur „not found“. Test in Task 6.
4. **Sehr kurzes oder leeres Geheimnis** → Schwärzen darf nicht jeden Text zerstören (leere Varianten ignorieren); `add` lehnt Geheimnisse unter 8 Zeichen ab. Tests in Task 3 und Task 7.
5. **Windows-Dialog blockiert** → Dialog läuft in `asyncio.to_thread`, damit der Server nicht einfriert, und ist `MB_TOPMOST | MB_SYSTEMMODAL`, damit er nicht hinter Fenstern verschwindet. Test in Task 5.

---

## Dateistruktur

```
pyproject.toml
README.md
src/web_vault/__init__.py
src/web_vault/site.py        # Site-Datenklasse, JSON, Validierung
src/web_vault/store.py       # SiteStore über keyring
src/web_vault/urls.py        # URL-Bindung, Herkunft, read_post_paths
src/web_vault/redact.py      # Geheimnis-Varianten, Schwärzen
src/web_vault/http_exec.py   # Anfrage ausführen, Antwort formen
src/web_vault/confirm.py     # Schreib-Bestätigung (Elicitation, MessageBox)
src/web_vault/audit.py       # Audit-Log
src/web_vault/server.py      # FastMCP-Tools
src/web_vault/cli.py         # web-vault-Befehl
tests/conftest.py            # FakeKeyring, Beispiel-Sites
tests/test_*.py
```

---

### Task 1: Projektgerüst, `Site` und `SiteStore`

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/web_vault/__init__.py`, `src/web_vault/site.py`, `src/web_vault/store.py`, `tests/conftest.py`
- Test: `tests/test_site.py`, `tests/test_store.py`

**Interfaces:**
- Produces:
  - `class SiteError(ValueError)`
  - `@dataclass(frozen=True) class Site: name: str; base_url: str; auth: Literal["bearer","basic","header"]; secret: str; description: str = ""; read_only: bool = False; read_post_paths: tuple[str, ...] = (); username: str | None = None; header_name: str | None = None; ca_file: str | None = None; proxy: str | None = None`
  - `Site.to_json() -> str`, `Site.from_json(name: str, raw: str) -> Site`, `Site.public_view() -> dict` (alles außer `secret`; `base_url` nur als Host-Angabe plus Basispfad)
  - `Site.__repr__` enthält das Geheimnis nicht (`secret` mit `field(repr=False)`)
  - `class SiteStore: __init__(self, backend: keyring.backend.KeyringBackend | None = None)`; `names() -> list[str]`; `get(name: str) -> Site` (wirft `SiteNotFound(name, available)`); `put(site: Site) -> None`; `remove(name: str) -> None`
  - `class SiteNotFound(KeyError)` mit Attributen `name`, `available`
  - Konstante `SERVICE = "web-vault-mcp"`, `INDEX_KEY = "__index__"`
  - `tests/conftest.py`: Fixture `fake_keyring` (In-Memory-`KeyringBackend`), Fixture `jira_site` (`bearer`, `https://jira.example.com`, Secret `pat-SECRET-123456`), `cloud_site` (`basic`, `https://kunde.atlassian.net`, `username="me@example.com"`, Secret `cloud-SECRET-abcdef`)

- [ ] **Step 1:** Branch `feat/initial-implementation` anlegen; `pyproject.toml` mit Paket `web-vault-mcp`, `requires-python = ">=3.12"`, Abhängigkeiten `mcp`, `httpx`, `keyring`, `truststore`, Extra `dev` = `pytest`, `pytest-asyncio`, `respx`, Script `web-vault = "web_vault.cli:main"`, `asyncio_mode = "auto"`. `.gitignore` mit `.venv/`, `__pycache__/`, `*.egg-info/`. `python -m venv .venv` und `.venv/Scripts/pip install -e .[dev]`.

- [ ] **Step 2: Failing tests schreiben**

```python
# tests/test_site.py
def test_roundtrip_json(jira_site):
    assert Site.from_json("firmen-jira", jira_site.to_json()) == jira_site

def test_repr_and_public_view_hide_secret(jira_site):
    assert "pat-SECRET" not in repr(jira_site)
    assert "secret" not in jira_site.public_view()
    assert "pat-SECRET" not in str(jira_site.public_view())

@pytest.mark.parametrize("url", ["http://jira.example.com", "ftp://x", "https://", "jira.example.com",
                                 "https://user:pw@jira.example.com", "https://jira.example.com/?a=1"])
def test_invalid_base_url(url):
    with pytest.raises(SiteError):
        Site(name="x", base_url=url, auth="bearer", secret="longenough")

def test_http_allowed_for_localhost():
    Site(name="x", base_url="http://localhost:8080", auth="bearer", secret="longenough")

def test_basic_requires_username():
    with pytest.raises(SiteError):
        Site(name="x", base_url="https://a.example", auth="basic", secret="longenough")

def test_header_requires_header_name():
    with pytest.raises(SiteError):
        Site(name="x", base_url="https://a.example", auth="header", secret="longenough")

@pytest.mark.parametrize("name", ["", "__index__", "a b", "Ä", "x" * 65])
def test_invalid_names(name):
    with pytest.raises(SiteError):
        Site(name=name, base_url="https://a.example", auth="bearer", secret="longenough")
```

```python
# tests/test_store.py
def test_put_get_names_remove(fake_keyring, jira_site, cloud_site):
    s = SiteStore(fake_keyring)
    s.put(jira_site); s.put(cloud_site)
    assert s.names() == sorted([jira_site.name, cloud_site.name])
    assert s.get(jira_site.name) == jira_site
    s.remove(jira_site.name)
    assert s.names() == [cloud_site.name]

def test_get_unknown_lists_available(fake_keyring, jira_site):
    s = SiteStore(fake_keyring); s.put(jira_site)
    with pytest.raises(SiteNotFound) as e:
        s.get("firmen-jria")
    assert e.value.available == [jira_site.name]
```

- [ ] **Step 3:** `pytest tests/test_site.py tests/test_store.py -v` → FAIL (Import-Fehler).
- [ ] **Step 4:** `site.py` und `store.py` implementieren. Validierung in `__post_init__`: Name `^[a-z0-9][a-z0-9-]{0,63}$`; `base_url` nur `https` (bzw. `http` für `localhost`/`127.0.0.1`), mit Host, ohne Userinfo/Query/Fragment, abschließender `/` wird entfernt; `read_post_paths` beginnen mit `/`.
- [ ] **Step 5:** Tests → PASS.
- [ ] **Step 6:** Commit `feat: add site model and keyring store`.

---

### Task 2: URL-Bindung

**Files:**
- Create: `src/web_vault/urls.py`
- Test: `tests/test_urls.py`

**Interfaces:**
- Consumes: `Site`
- Produces:
  - `class PathRejected(ValueError)`
  - `build_url(site: Site, path: str, query: dict[str, str | list[str]] | None = None) -> httpx.URL`
  - `same_origin(a: httpx.URL, b: httpx.URL) -> bool` (Schema, Host case-insensitiv, effektiver Port)
  - `is_read_post_allowed(site: Site, path: str) -> bool` (exakter Pfadvergleich nach Normalisierung, ohne Query)

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.parametrize("path", [
    "https://evil.example/x", "//evil.example/x", "\\\\evil\\x", "/a\\b",
    "http:/x", "javascript:alert(1)", "/../../etc", "/%2e%2e/x", "/rest/%2F..%2F..", "", "rest/api",
])
def test_rejected_paths(jira_site, path):
    with pytest.raises(PathRejected):
        build_url(jira_site, path)

def test_base_path_is_kept_and_cannot_be_escaped():
    s = Site(name="c", base_url="https://firma.example/confluence", auth="bearer", secret="longenough")
    assert str(build_url(s, "/rest/api/content")) == "https://firma.example/confluence/rest/api/content"
    with pytest.raises(PathRejected):
        build_url(s, "/../jira/rest")

def test_query_in_path_is_merged_and_encoded(jira_site):
    u = build_url(jira_site, "/rest/api/2/search?jql=project=ABC", {"fields": "summary", "q": "Größe"})
    assert u.host == "jira.example.com"
    assert u.params["jql"] == "project=ABC"
    assert u.params["q"] == "Größe"

def test_same_origin():
    assert same_origin(httpx.URL("https://A.example/x"), httpx.URL("https://a.example:443/y"))
    assert not same_origin(httpx.URL("https://a.example"), httpx.URL("http://a.example"))
    assert not same_origin(httpx.URL("https://a.example"), httpx.URL("https://login.microsoftonline.com"))

def test_read_post_paths():
    s = Site(name="j", base_url="https://j.example", auth="bearer", secret="longenough",
             read_post_paths=("/rest/api/2/search",))
    assert is_read_post_allowed(s, "/rest/api/2/search")
    assert is_read_post_allowed(s, "/rest/api/2/search?x=1")
    assert not is_read_post_allowed(s, "/rest/api/2/search/../issue")
    assert not is_read_post_allowed(s, "/rest/api/2/issue")
```

- [ ] **Step 2:** Tests → FAIL.
- [ ] **Step 3:** Implementieren: Pfad muss mit genau einem `/` beginnen; Prozent-Dekodierung **vor** der Prüfung auf `..`, `\` und `//`; Pfadsegmente normalisieren; Ergebnis muss mit dem Basispfad beginnen; abschließend `same_origin(result, base)` als zweite Sicherung.
- [ ] **Step 4:** Tests → PASS.
- [ ] **Step 5:** Commit `feat: bind requests to the site origin`.

---

### Task 3: Schwärzen

**Files:**
- Create: `src/web_vault/redact.py`
- Test: `tests/test_redact.py`

**Interfaces:**
- Consumes: `Site`
- Produces:
  - `REDACTED = "[REDACTED]"`
  - `secret_variants(site: Site) -> list[str]` – Secret im Klartext, URL-kodiert (`quote` und `quote_plus`), Base64 des Secrets, bei `basic` Base64 von `username:secret`; leere und doppelte Einträge entfernt, längste zuerst
  - `redact(text: str, variants: list[str]) -> str`

- [ ] **Step 1: Failing tests**

```python
def test_all_variants_redacted(cloud_site):
    import base64, urllib.parse
    v = secret_variants(cloud_site)
    basic = base64.b64encode(b"me@example.com:cloud-SECRET-abcdef").decode()
    text = f"a cloud-SECRET-abcdef b {urllib.parse.quote('cloud-SECRET-abcdef')} c Basic {basic}"
    out = redact(text, v)
    assert "cloud-SECRET" not in out and basic not in out
    assert out.count(REDACTED) == 3

def test_empty_variants_do_not_break_text():
    assert redact("hello", ["", "x" * 0]) == "hello"

def test_secret_with_special_chars():
    s = Site(name="g", base_url="https://g.example", auth="bearer", secret="a+b/c=d&e%f")
    assert "a+b/c=d&e%f" not in redact("tok=a+b/c=d&e%f;", secret_variants(s))
```

- [ ] **Step 2:** Tests → FAIL. **Step 3:** Implementieren (einfaches `str.replace` je Variante, längste zuerst). **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: redact known secrets`.

---

### Task 4: HTTP-Ausführung

**Files:**
- Create: `src/web_vault/http_exec.py`
- Test: `tests/test_http_exec.py`

**Interfaces:**
- Consumes: `Site`, `build_url`, `same_origin`, `secret_variants`, `redact`, `REDACTED`
- Produces:
  - `MAX_BODY_CHARS = 200_000`, `MAX_REDIRECTS = 5`, `TIMEOUT_S = 30.0`
  - `ALLOWED_REQUEST_HEADERS = {"accept", "accept-language", "content-type", "x-atlassian-token", "x-github-api-version"}`
  - `FORWARDED_RESPONSE_HEADERS = {"content-type", "location", "link", "retry-after", "x-total", "x-total-pages", "x-next-page"}`
  - `class RequestRejected(ValueError)` (Header gesperrt usw.)
  - `@dataclass class WebResult: status: int; headers: dict[str, str]; body: str; truncated: bool; note: str | None` und `WebResult.to_dict() -> dict`
  - `make_client(site: Site) -> httpx.AsyncClient` (`truststore.SSLContext`, oder `ca_file` wenn gesetzt; `proxy=site.proxy`; `trust_env=True`; `follow_redirects=False`; `timeout=TIMEOUT_S`)
  - `async def execute(site: Site, method: str, path: str, *, query=None, headers: dict[str, str] | None = None, body: dict | list | str | None = None, client: httpx.AsyncClient | None = None) -> WebResult`

- [ ] **Step 1: Failing tests** (mit `respx`)

```python
async def test_bearer_header_sent(jira_site, respx_mock):
    r = respx_mock.get("https://jira.example.com/rest/api/2/myself").respond(json={"name": "w"})
    res = await execute(jira_site, "GET", "/rest/api/2/myself")
    assert r.calls[0].request.headers["authorization"] == "Bearer pat-SECRET-123456"
    assert res.status == 200 and '"name"' in res.body

async def test_basic_and_custom_header_auth(cloud_site, respx_mock): ...
    # basic: Authorization == "Basic " + b64("me@example.com:cloud-SECRET-abcdef")
    # header-Site mit header_name="PRIVATE-TOKEN": Header PRIVATE-TOKEN == secret, kein Authorization

@pytest.mark.parametrize("h", ["Authorization", "cookie", "Proxy-Authorization", "X-Forwarded-Host"])
async def test_blocked_request_headers(jira_site, h):
    with pytest.raises(RequestRejected):
        await execute(jira_site, "GET", "/x", headers={h: "v"})

async def test_cross_origin_redirect_not_followed(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(302, headers={"Location": "https://login.microsoftonline.com/abc"})
    entra = respx_mock.get("https://login.microsoftonline.com/abc")
    res = await execute(jira_site, "GET", "/x")
    assert not entra.called
    assert res.status == 302 and "login.microsoftonline.com" in res.note
    assert "web-vault set-secret firmen-jira" in res.note

async def test_same_origin_redirect_followed_max_5(jira_site, respx_mock): ...
    # /a -> /b -> 200: Auth-Header bei beiden Requests; Kette von 6 -> Ergebnis mit note "too many redirects", kein 7. Request

async def test_secret_redacted_and_set_cookie_dropped(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(
        200, text="token=pat-SECRET-123456", headers={"Set-Cookie": "JSESSIONID=1", "X-Total": "3"})
    res = await execute(jira_site, "GET", "/x")
    assert "pat-SECRET" not in res.body
    assert "set-cookie" not in {k.lower() for k in res.headers}
    assert res.headers["x-total"] == "3"

async def test_401_hint(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").respond(401)
    assert "web-vault set-secret firmen-jira" in (await execute(jira_site, "GET", "/x")).note

async def test_truncation_and_binary(jira_site, respx_mock): ...
    # Body von 250_000 Zeichen -> len(body) == MAX_BODY_CHARS, truncated True, note erwähnt Paginierung
    # Content-Type image/png -> body == "", note nennt Typ und Größe in Bytes

async def test_network_error_has_no_secret(jira_site, respx_mock):
    respx_mock.get("https://jira.example.com/x").mock(side_effect=httpx.ConnectError("boom pat-SECRET-123456"))
    res = await execute(jira_site, "GET", "/x")
    assert res.status == 0 and "pat-SECRET" not in res.note

async def test_json_body_sets_content_type(jira_site, respx_mock): ...
    # body={"a": 1} -> Request-Content-Type application/json; str-Body unverändert gesendet
```

- [ ] **Step 2:** Tests → FAIL.
- [ ] **Step 3:** Implementieren. Redirects manuell in einer Schleife; bei 303 → `GET` ohne Body, sonst Methode behalten. Text-Dekodierung über `response.text` (httpx wählt Zeichensatz). Als binär gilt jeder Content-Type, der nicht `text/*`, `*json*`, `*xml*`, `*javascript*` ist. `note`, `body` und alle Header-Werte laufen durch `redact`, **bevor** `WebResult` gebaut wird. Exceptions werden zu `WebResult(status=0, note=<redigierte Fehlerklasse + Nachricht>)`.
- [ ] **Step 4:** Tests → PASS.
- [ ] **Step 5:** Commit `feat: execute bound requests with redaction`.

---

### Task 5: Schreib-Bestätigung und Audit-Log

**Files:**
- Create: `src/web_vault/confirm.py`, `src/web_vault/audit.py`
- Test: `tests/test_confirm.py`, `tests/test_audit.py`

**Interfaces:**
- Consumes: `Site`, `redact`, `secret_variants`
- Produces:
  - `@dataclass class WriteRequest: site: str; method: str; url: str; body_preview: str` und `format_summary(req: WriteRequest) -> str` (Body-Vorschau max. 2 000 Zeichen, dann „… (N Zeichen insgesamt)“)
  - `Decision = Literal["confirmed", "declined", "cancelled", "unavailable"]`
  - `async def confirm_write(req: WriteRequest, *, elicit: Callable[[str], Awaitable[str]] | None, dialog: Callable[[str], bool] | None) -> Decision` – `elicit` liefert `"accept" | "decline" | "cancel"`; Reihenfolge: `elicit` (falls nicht `None`), sonst `dialog` via `asyncio.to_thread`, sonst `"unavailable"`; jede Exception → `"unavailable"`
  - `windows_dialog(summary: str) -> bool` – `ctypes.windll.user32.MessageBoxW` mit `MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_TOPMOST | MB_SYSTEMMODAL`, Titel „web-vault: Schreiben bestätigen?“; `True` nur bei `IDYES`
  - `audit_log_path() -> Path` (`%LOCALAPPDATA%\web-vault-mcp\audit.log`), `write_audit(site: str, method: str, path: str, decision: Decision, status: int | None, *, path_override: Path | None = None) -> None` – eine Zeile JSON pro Eintrag mit ISO-Zeitstempel

- [ ] **Step 1: Failing tests**

```python
async def test_elicit_accept_confirms():
    assert await confirm_write(REQ, elicit=fake("accept"), dialog=None) == "confirmed"

@pytest.mark.parametrize("answer,expected", [("decline", "declined"), ("cancel", "cancelled")])
async def test_elicit_other_answers(answer, expected):
    assert await confirm_write(REQ, elicit=fake(answer), dialog=lambda s: True) == expected

async def test_dialog_used_when_no_elicit_and_runs_off_loop():
    seen = {}
    def dialog(s):
        seen["thread"] = threading.current_thread() is not threading.main_thread()
        return True
    assert await confirm_write(REQ, elicit=None, dialog=dialog) == "confirmed"
    assert seen["thread"]

async def test_nothing_available_or_errors_fail_closed():
    assert await confirm_write(REQ, elicit=None, dialog=None) == "unavailable"
    assert await confirm_write(REQ, elicit=raising(), dialog=None) == "unavailable"

def test_summary_truncates_body():
    s = format_summary(WriteRequest("j", "POST", "https://j.example/x", "a" * 5000))
    assert "POST" in s and "https://j.example/x" in s and "5000" in s and len(s) < 2500

def test_audit_line_has_no_body(tmp_path):
    p = tmp_path / "audit.log"
    write_audit("j", "POST", "/rest/api/2/issue", "confirmed", 201, path_override=p)
    rec = json.loads(p.read_text().strip())
    assert rec["decision"] == "confirmed" and rec["status"] == 201 and "body" not in rec
```

- [ ] **Step 2:** FAIL. **Step 3:** Implementieren. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: confirm writes and audit them`.

---

### Task 6: MCP-Server

**Files:**
- Create: `src/web_vault/server.py`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `SiteStore`, `SiteNotFound`, `execute`, `WebResult`, `RequestRejected`, `PathRejected`, `is_read_post_allowed`, `build_url`, `confirm_write`, `WriteRequest`, `windows_dialog`, `write_audit`, `redact`, `secret_variants`
- Produces:
  - `create_server(store: SiteStore | None = None, *, dialog=windows_dialog) -> FastMCP` (Server-Name `web-vault`)
  - Tools: `list_sites() -> list[dict]`; `web_read(site: str, path: str, query: dict | None = None, headers: dict | None = None, body: dict | list | str | None = None) -> dict`; `web_write(site: str, method: str, path: str, body: dict | list | str | None = None, query: dict | None = None, headers: dict | None = None, ctx: Context) -> dict`
  - `def run() -> None` (stdio)

- [ ] **Step 1: Failing tests** – Tools über den In-Memory-Client des SDK aufrufen (`mcp.shared.memory.create_connected_server_and_client_session`, mit `elicitation_callback` für die Elicitation-Fälle), Store mit `fake_keyring`, HTTP mit `respx`:

```python
async def test_list_sites_has_no_secrets(...):        # kein "SECRET" im gesamten Ergebnis-Text
async def test_unknown_site_names_available(...):     # web_read("firmen-jria", ...) -> Fehlertext enthält "firmen-jira"
async def test_read_get_ok(...):                     # GET kommt an, Ergebnis-Dict hat status/body
async def test_read_post_only_on_allowed_paths(...):  # POST /rest/api/2/search ok; POST /rest/api/2/issue -> Fehler, kein Request
async def test_write_rejected_on_read_only_site(...): # kein Request, keine Bestätigungsabfrage
async def test_write_rejects_get_method(...):         # method "GET" -> Fehler
async def test_write_confirmed_via_elicitation(...):  # Callback "accept" -> Request gesendet, Audit "confirmed"
async def test_write_declined_sends_nothing(...):     # "decline" -> kein Request, Ergebnis nennt Ablehnung
async def test_write_falls_back_to_dialog(...):       # Client ohne Elicitation -> dialog() aufgerufen
async def test_write_summary_is_redacted(...):        # Body mit Secret -> Elicitation-Text ohne Secret
```

- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementieren. Elicitation nur, wenn `ctx.session.client_params.capabilities.elicitation` gesetzt ist; dann `ctx.elicit(message=format_summary(req), schema=<leeres Pydantic-Modell>)` und `result.action` weiterreichen. Die URL wird vor der Bestätigung mit `build_url` gebaut, damit die Abfrage die echte Ziel-URL zeigt. Tool-Beschreibungen: `site` ist ein Name aus `list_sites`; typische APIs (Jira `/rest/api/2`, Cloud `/rest/api/3`, Confluence `/rest/api/content`, GitHub `https://api.github.com`-Pfade, GitLab `/api/v4`); Schreiben fragt den Benutzer. Fehler werden als Tool-Fehler mit redigiertem Text zurückgegeben.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: expose read and write tools over MCP`.

---

### Task 7: CLI

**Files:**
- Create: `src/web_vault/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `Site`, `SiteError`, `SiteStore`, `execute`, `run`
- Produces: `main(argv: list[str] | None = None, *, store: SiteStore | None = None, getpass_fn=getpass.getpass) -> int`
  - `add <name> --url URL --auth {bearer,basic,header} [--user U] [--header-name H] [--description D] [--read-only] [--read-post-path P]... [--ca-file F] [--proxy P] [--preset {jira-dc,jira-cloud,confluence,github,gitlab,wrike}]`
  - `set-secret <name>`, `remove <name>`, `list`, `test <name>`, `serve`
  - Presets setzen nur `read_post_paths`-Vorschläge: `jira-dc` → `/rest/api/2/search`; `jira-cloud` → `/rest/api/3/search/jql`; `confluence` → keine; `github` → keine (GraphQL bewusst nicht); `gitlab` → keine; `wrike` → keine

- [ ] **Step 1: Failing tests** (`fake_keyring`, `getpass_fn` gefälscht, `capsys`)

```python
def test_add_prompts_secret_and_stores(...):        # getpass-Antwort landet in store.get(...).secret; Ausgabe enthält sie nicht
def test_add_rejects_short_secret(...):             # "short" -> Rückgabe != 0, nichts gespeichert
def test_add_rejects_existing_name(...):            # zweites add gleicher Name -> Fehler, Hinweis auf set-secret
def test_add_preset_jira_dc(...):                   # read_post_paths == ("/rest/api/2/search",)
def test_set_secret_replaces_only_secret(...):      # übrige Felder unverändert
def test_list_shows_no_secret(...):                 # capsys-Ausgabe ohne Secret, mit Name/Host/read_only
def test_test_command_prints_status_only(...):      # respx 200 -> Ausgabe "200", kein Body
def test_unknown_site_message(...):                 # remove/test unbekannt -> verfügbare Namen
```

- [ ] **Step 2:** FAIL. **Step 3:** Implementieren mit `argparse`; `serve` ruft `web_vault.server.run()`. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: add web-vault CLI`.

---

### Task 8: README, Einbindung, Rauchtest

**Files:**
- Create: `README.md`

- [ ] **Step 1:** README (Deutsch): Zweck, Bedrohungsmodell in drei Sätzen, Installation (venv + pip, oder `uv tool install .`), Seiten anlegen (eigenes Terminal, **nicht** über Claude oder `!`), Einbindung `claude mcp add --scope user web-vault -- <absoluter Pfad>\.venv\Scripts\web-vault.exe serve`, Berechtigungen (`allow`: `mcp__web-vault__list_sites`, `mcp__web-vault__web_read`), Deny-Liste als Vorschlag für `~/.claude/settings.json` (`Bash(cmdkey:*)`, `Bash(vaultcmd:*)`, `PowerShell(*CredentialManager*)`, `PowerShell(*Get-StoredCredential*)`, `Bash(*keyring*)`, `PowerShell(*keyring*)`), Hinweis, dass diese Regeln eine Hürde und kein Schloss sind; Rezepte für Jira-DC-PAT, Atlassian-Cloud-API-Token, GitHub/GitLab-Token, Wrike.
- [ ] **Step 2:** Volle Testsuite: `.venv/Scripts/python -m pytest -v` → alle PASS.
- [ ] **Step 3:** Rauchtest ohne echte Zugangsdaten: `web-vault serve` startet und beantwortet `initialize` + `tools/list` (kleines Skript über `mcp.client.stdio`) mit den drei Tools.
- [ ] **Step 4:** Commit `docs: add README with setup and permissions`.
- [ ] **Step 5 (Wolfgang):** Einbindung in Claude Code und Deny-Regeln setzen, erste Seite mit `web-vault add` anlegen. Nicht durch Claude ausführen – Einstellungen und Tokens sind Wolfgangs Schritte.
