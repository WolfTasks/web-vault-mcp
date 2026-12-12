# web-vault-mcp

Lokaler MCP-Server (stdio), der Zugangsdaten für Webseiten und Web-APIs (Jira, Confluence, GitHub, GitLab, Wrike, ...) im Windows-Anmeldeinformationsspeicher hält. Claude Code ruft die Seiten über drei Tools auf (`list_sites`, `web_read`, `web_write`), sieht die Token aber nie.

## Bedrohungsmodell

Token werden nur im eigenen Terminal verdeckt eingegeben, liegen im Anmeldeinformationsspeicher und werden vom Server erst beim Request eingesetzt; Antworten und Fehlermeldungen werden von Token-Varianten bereinigt, und `site`/`path` können keine fremde Adresse ansteuern (kein Token-Abfluss an andere Hosts). Jeder Schreibzugriff muss einzeln bestätigt werden. **Nicht** geschützt ist man gegen ein absichtlich bösartiges Programm unter demselben Windows-Benutzer: Der Anmeldeinformationsspeicher ist für jeden Prozess dieses Benutzers lesbar. Die Deny-Regeln unten sind dagegen nur eine Hürde, kein Schloss; eine echte Trennung bräuchte einen eigenen Windows-Benutzer.

## Installation

Voraussetzung: Python >= 3.12 (getestet mit 3.14), Windows.

```bat
python -m venv .venv
.venv\Scripts\pip install -e .
```

Dev-Extras (`pip install -e .[dev]`) nur für die Entwicklung (Tests). Alternative: `uv tool install .`; der Pfad zu `web-vault.exe` ist dann der von `uv tool dir`/`uv tool update-shell` gemeldete.

## Seiten anlegen

**Nur in einem eigenen Terminal, nicht über Claude und nicht über `!` in Claude Code**, sonst landen Eingaben im Gesprächsverlauf. Das Token wird verdeckt abgefragt (mindestens 8 Zeichen, keine Leerzeichen/Zeilenumbrüche).

```bat
.venv\Scripts\web-vault.exe add NAME --url URL --auth bearer|basic|header [--user U] [--header-name H]
        [--description TEXT] [--read-only] [--read-post-path PFAD]... [--ca-file PEM] [--proxy URL]
        [--preset jira-dc|jira-cloud|confluence|github|gitlab|wrike]
.venv\Scripts\web-vault.exe list              :: Seiten ohne Token
.venv\Scripts\web-vault.exe test NAME         :: GET /, nur Statuscode
.venv\Scripts\web-vault.exe set-secret NAME   :: Token ersetzen
.venv\Scripts\web-vault.exe remove NAME
```

`--preset` setzt nur die `read_post_paths` (POST-Endpunkte, die `web_read` als Lesezugriff erlaubt, z. B. Suche); mit `--read-post-path` lassen sie sich selbst festlegen. `--read-only` sperrt `web_write` für die Seite.

### Rezepte

Die Beispiele setzen voraus, dass das venv aktiv ist (`.venv\Scripts\activate`); sonst `.venv\Scripts\web-vault.exe` statt `web-vault` verwenden.

```bat
:: Jira Data Center / Server: Personal Access Token (Bearer)
web-vault add jira --url https://jira.firma.example --auth bearer --preset jira-dc --description "Jira DC"

:: Atlassian Cloud (Jira): E-Mail + API-Token (Basic)
web-vault add jira-cloud --url https://DEINE-SEITE.atlassian.net --auth basic --user du@firma.example --preset jira-cloud

:: Confluence Data Center: PAT (Bearer); Cloud: wie Jira Cloud mit --auth basic --user
web-vault add confluence --url https://confluence.firma.example --auth bearer --preset confluence

:: GitHub: Token (Bearer), API-Host
web-vault add github --url https://api.github.com --auth bearer --preset github

:: GitLab: Personal Access Token als Header ...
web-vault add gitlab --url https://gitlab.firma.example --auth header --header-name PRIVATE-TOKEN --preset gitlab
:: ... oder als Bearer
web-vault add gitlab --url https://gitlab.firma.example --auth bearer --preset gitlab

:: Wrike: permanentes Token (Bearer)
web-vault add wrike --url https://www.wrike.com --auth bearer --preset wrike
```

Hinweise: Der Proxy darf keine Zugangsdaten in der URL enthalten (`user:pass@` wird abgelehnt); erlaubt sind http, https und socks5. Interne Zertifizierungsstellen mit `--ca-file`, Firmen-Proxy mit `--proxy`. Für reine Lese-Seiten am besten ein Token mit nur lesenden Rechten verwenden und zusätzlich `--read-only` setzen.

## Einbindung in Claude Code

Das Ändern der Claude-Code-Einstellungen und das Anlegen der Token sind **Wolfgangs eigene Schritte**; sie werden nicht durch Claude ausgeführt.

```bat
claude mcp add --scope user web-vault -- C:\ABSOLUTER\PFAD\web-vault-mcp\.venv\Scripts\web-vault.exe serve
```

### Berechtigungen (`~/.claude/settings.json`)

Lesen darf ohne Rückfrage laufen, Schreiben nicht (`web_write` bewusst **nicht** in `allow`; die Bestätigung kommt zusätzlich vom Server):

```json
{
  "permissions": {
    "allow": [
      "mcp__web-vault__list_sites",
      "mcp__web-vault__web_read"
    ]
  }
}
```

Hinweis: `web_read` erlaubt auch POST auf die `read_post_paths` der Seite (z. B. Suche) und ist dann ohne Rückfrage freigegeben.

### Deny-Regeln als Hürde

Gegen das Auslesen des Anmeldeinformationsspeichers durch Claude selbst. Die Syntax wurde gegen die offizielle Dokumentation (https://code.claude.com/docs/en/permissions) geprüft: `Bash(...)`/`PowerShell(...)` mit `*` als Platzhalter an beliebiger Stelle, `Bash(cmd:*)` ist gleichbedeutend mit `Bash(cmd *)`; Deny wird vor Ask und Allow ausgewertet. Die Auswahl der Muster selbst ist ein Vorschlag.

```json
{
  "permissions": {
    "deny": [
      "Bash(cmdkey *)",
      "Bash(vaultcmd *)",
      "Bash(*keyring*)",
      "PowerShell(*CredentialManager*)",
      "PowerShell(*Get-StoredCredential*)",
      "PowerShell(*keyring*)",
      "PowerShell(cmdkey *)",
      "PowerShell(vaultcmd *)"
    ]
  }
}
```

- Syntax bestätigt: alle Formen oben sind gültige Regelsyntax. `Bash(cmdkey:*)` aus der Spezifikation ist äquivalent zu `Bash(cmdkey *)`.
- Ungeprüfter Vorschlag: die beiden zusätzlichen `PowerShell(cmdkey *)`/`PowerShell(vaultcmd *)`-Regeln sowie die Wirksamkeit der Muster gegen konkrete Umgehungen (z. B. `cmdkey.exe` über Pfad, `sh -c '...'`, Python-Einzeiler ohne das Wort `keyring`, Zugriff über `ctypes`/`advapi32`).
- Die Dokumentation sagt selbst, dass Bash-Deny-Regeln den üblich geschriebenen Aufruf stoppen, aber **keine Sicherheitsgrenze** sind (andere Schreibweisen, `bash -c`, absolute Pfade umgehen sie). Dasselbe Windows-Konto kann den Speicher immer lesen: **Hürde, kein Schloss.**

## Schreibzugriffe und Bestätigung

`web_write` (POST/PUT/PATCH/DELETE) fragt bei jedem Aufruf nach, bevor etwas gesendet wird:

1. Unterstützt der Client Elicitation (Claude Code), erscheint ein Formular mit Seite, Methode, URL und (bereinigtem) Body; bestätigen oder ablehnen.
2. Sonst öffnet sich ein Windows-Dialog; Vorgabe ist „Nein“.
3. Ablehnung, Abbruch oder Fehler: es wird nichts gesendet. Protokolliert (eine Zeile ohne Body in `%LOCALAPPDATA%\web-vault-mcp\audit.log`) werden alle Versuche, die bis zur Bestätigung gelangt sind, außer wenn die Elicitation selbst mit einem Fehler scheitert. Ablehnungen davor (Seite schreibgeschützt, Pfad, Header oder Methode nicht erlaubt) werden nicht protokolliert.
4. Weiterleitungen (3xx) folgt der Server nur bei GET (gleicher Ursprung, innerhalb des Basispfads). Nach einem Schreibzugriff folgt er nie: Claude bekommt Status, Location und einen Hinweis und kann eine neue Anfrage stellen, die erneut bestätigt wird.

Dies ist in den Tests geprüft, muss aber **einmal live in Claude Code** verifiziert werden: erster Schreibzugriff gegen ein harmloses Ziel, z. B. ein Kommentar an einem Test-Ticket.

## Rauchtest

```bat
.venv\Scripts\python scripts\smoke_stdio.py
```

Startet `web-vault serve` mit einem leeren Test-Schlüsselbund (`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`), führt `initialize` und `tools/list` aus und prüft, dass genau `list_sites`, `web_read`, `web_write` vorhanden sind. Tests: `.venv\Scripts\python -m pytest -q`.

## Bekannte Grenzen

- Scheitert die Elicitation selbst mit einem Fehler, entsteht keine Audit-Zeile (gesendet wird dann trotzdem nichts).
- Antworten werden bei 80 000 Zeichen abgeschnitten.
- Nur Token/Passwörter; Anmeldung per Browser (OAuth/SSO) wird noch nicht unterstützt.
- GitHub-GraphQL ist bewusst nicht als Lese-POST vorgesehen.
- Schutz gegen Prozesse desselben Windows-Benutzers nur als Hürde (siehe Bedrohungsmodell).
