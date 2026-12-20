# web-vault-mcp

[English](README.md) · **Deutsch**

Lokaler MCP-Server (stdio), der Zugangsdaten für Webseiten und Web-APIs (Jira, Confluence, GitHub, GitLab, Wrike, ...) im Windows-Anmeldeinformationsspeicher hält. Claude Code ruft die Seiten über drei Tools auf (`list_sites`, `web_read`, `web_write`), sieht die Token aber nie.

## Bedrohungsmodell

Token werden nur im eigenen Fenster bzw. Terminal verdeckt eingegeben, liegen im Anmeldeinformationsspeicher und werden vom Server erst beim Request eingesetzt; Antworten und Fehlermeldungen werden von Token-Varianten bereinigt, und `site`/`path` können keine fremde Adresse ansteuern (kein Token-Abfluss an andere Hosts). Jeder Schreibzugriff muss einzeln bestätigt werden. **Nicht** geschützt ist man gegen ein absichtlich bösartiges Programm unter demselben Windows-Benutzer: Der Anmeldeinformationsspeicher ist für jeden Prozess dieses Benutzers lesbar. Die Deny-Regeln unten sind dagegen nur eine Hürde, kein Schloss; eine echte Trennung bräuchte einen eigenen Windows-Benutzer.

## Installation

Voraussetzung: Windows 10/11 (x64). Python wird nicht benötigt, es ist im Setup enthalten.

1. `web-vault-setup-<version>.exe` von der [Releases-Seite](https://github.com/WolfTasks/web-vault-mcp/releases) laden. Optional die Prüfsumme vergleichen: `certutil -hashfile web-vault-setup-<version>.exe SHA256` gegen die `.sha256`-Datei.
2. Setup starten. Es ist (noch) nicht signiert; Windows SmartScreen zeigt daher „Der Computer wurde durch Windows geschützt“: **Weitere Informationen → Trotzdem ausführen**.
3. Installiert wird nur für den eigenen Benutzer, ohne Adminrechte, nach `%LOCALAPPDATA%\Programs\web-vault-mcp`.
4. Ist Claude Code installiert, bietet das Setup **„In Claude Code eintragen“** an. Das führt aus:
   ```bat
   claude mcp add --scope user web-vault -- "%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe" -m web_vault serve
   ```
   Ohne den Haken (oder wenn es fehlschlägt) diesen Befehl selbst ausführen. In PowerShell stattdessen `"$env:LOCALAPPDATA\Programs\web-vault-mcp\python\python.exe"` schreiben, weil PowerShell `%LOCALAPPDATA%` nicht auflöst.

   Der Haken ersetzt einen vorhandenen Eintrag `web-vault` auf Benutzer-Ebene (z. B. eine Entwicklungsinstallation). Er ist vorab gesetzt; eine stille Installation (`/VERYSILENT`) trägt daher ebenfalls ein, außer mit `/TASKS=""`. Ein Update oder eine Deinstallation beendet den web-vault-Server eines laufenden Claude Code; danach in Claude Code mit `/mcp` neu verbinden oder Claude Code neu starten.
5. Die [Berechtigungen](#berechtigungen) setzt du selbst; das Setup ändert `~/.claude/settings.json` nicht.

**Aktualisieren:** neue Setup-Datei einfach darüber installieren. Gespeicherte Seiten bleiben erhalten.

**Deinstallieren:** über Windows-Einstellungen → Apps oder den Startmenü-Eintrag. Die Deinstallation fragt, ob auch alle gespeicherten Seiten samt Token gelöscht werden sollen (Vorgabe: Nein), und entfernt den Eintrag in Claude Code, falls das Setup ihn angelegt hat.

## Seiten verwalten

**Nur im eigenen Fenster oder Terminal, nicht über Claude und nicht über `!` in Claude Code**, sonst landen Eingaben im Gesprächsverlauf.

### Verwaltungsfenster

Startmenü → **web-vault** (oder `python -m web_vault gui`). Dort Seiten anlegen, bearbeiten, Token ersetzen, die Verbindung testen und Seiten entfernen. Eine **Vorlage** (Jira Data Center, Jira Cloud, Confluence, GitHub, GitLab, Wrike) füllt Anmeldeart und Lese-POST-Pfade vor und zeigt, was als Benutzer und Token gehört.

Das Token-Feld ist immer verdeckt und lässt sich nicht kopieren. Beim Bearbeiten bleibt es leer; leer lassen behält das gespeicherte Token. Mindestens 8 Zeichen, keine Leerzeichen am Anfang oder Ende, keine Zeilenumbrüche (typische Einfüge-Fehler werden abgelehnt, nicht stillschweigend korrigiert).

Die Sprache von Fenster, Setup und Kommandozeile folgt der Windows-Anzeigesprache (Deutsch, sonst Englisch); `WEB_VAULT_LANG=de` bzw. `en` erzwingt eine Sprache.

### Kommandozeile

Mit dem Setup: `"%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe" -m web_vault ...`; in einer Entwicklungsinstallation `web-vault ...`.

```bat
web-vault add NAME --url URL --auth bearer|basic|header [--user U] [--header-name H]
        [--description TEXT] [--read-only] [--read-post-path PFAD]... [--ca-file PEM] [--proxy URL]
        [--preset jira-dc|jira-cloud|confluence|github|gitlab|wrike]
web-vault list              :: Seiten ohne Token
web-vault test NAME         :: GET /, nur Statuscode
web-vault set-secret NAME   :: Token ersetzen
web-vault remove NAME
web-vault purge [--yes]     :: alle Seiten samt Token löschen
web-vault gui               :: Verwaltungsfenster
```

`--preset` setzt nur die `read_post_paths` (POST-Endpunkte, die `web_read` als Lesezugriff erlaubt, z. B. Suche); mit `--read-post-path` lassen sie sich selbst festlegen. `--read-only` sperrt `web_write` für die Seite.

### Rezepte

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

Das Ändern der Claude-Code-Einstellungen und das Anlegen der Token sind **deine eigenen Schritte**; sie werden nicht durch Claude ausgeführt. Den MCP-Eintrag legt auf Wunsch das Setup an (siehe [Installation](#installation)).

### Berechtigungen

In `~/.claude/settings.json`: Lesen darf ohne Rückfrage laufen, Schreiben nicht (`web_write` bewusst **nicht** in `allow`; die Bestätigung kommt zusätzlich vom Server):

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

- Syntax bestätigt: alle Formen oben sind gültige Regelsyntax. `Bash(cmdkey:*)` ist äquivalent zu `Bash(cmdkey *)`.
- Ungeprüfter Vorschlag: die beiden zusätzlichen `PowerShell(cmdkey *)`/`PowerShell(vaultcmd *)`-Regeln sowie die Wirksamkeit der Muster gegen konkrete Umgehungen (z. B. `cmdkey.exe` über Pfad, `sh -c '...'`, Python-Einzeiler ohne das Wort `keyring`, Zugriff über `ctypes`/`advapi32`).
- Die Dokumentation sagt selbst, dass Bash-Deny-Regeln den üblich geschriebenen Aufruf stoppen, aber **keine Sicherheitsgrenze** sind (andere Schreibweisen, `bash -c`, absolute Pfade umgehen sie). Dasselbe Windows-Konto kann den Speicher immer lesen: **Hürde, kein Schloss.**

## Schreibzugriffe und Bestätigung

`web_write` (POST/PUT/PATCH/DELETE) fragt bei jedem Aufruf nach, bevor etwas gesendet wird:

1. Unterstützt der Client Elicitation (Claude Code), erscheint ein Formular mit Seite, Methode, URL und (bereinigtem) Body; bestätigen oder ablehnen.
2. Sonst öffnet sich ein Windows-Dialog; Vorgabe ist „Nein“.
   Im Container-Modus kommt immer der Windows-Dialog: Ein Prozess im Container kann den Verbindungsschlüssel lesen und könnte das Formular sonst selbst beantworten.
3. Ablehnung, Abbruch oder Fehler: es wird nichts gesendet. Protokolliert (eine Zeile ohne Body in `%LOCALAPPDATA%\web-vault-mcp\audit.log`) werden alle Versuche, die bis zur Bestätigung gelangt sind, außer wenn die Elicitation selbst mit einem Fehler scheitert. Ablehnungen davor (Seite schreibgeschützt, Pfad, Header oder Methode nicht erlaubt) werden nicht protokolliert.
4. Weiterleitungen (3xx) folgt der Server nur bei GET (gleicher Ursprung, innerhalb des Basispfads). Nach einem Schreibzugriff folgt er nie: Claude bekommt Status, Location und einen Hinweis und kann eine neue Anfrage stellen, die erneut bestätigt wird.

Dies ist in den Tests geprüft, muss aber **einmal live in Claude Code** verifiziert werden: erster Schreibzugriff gegen ein harmloses Ziel, z. B. ein Kommentar an einem Test-Ticket.

## Container-Modus (Firmenrechner)

Für PCs, auf denen Claude Code in einem Incus-Container in WSL läuft und Windows nicht direkt erreicht (WSL im Modus `nat`). web-vault läuft dann als kleiner lokaler HTTP-Dienst unter Windows (`127.0.0.1:8765`, geschützt durch einen Verbindungsschlüssel als Bearer-Token), und ein Reverse-SSH-Tunnel führt ihn durch WSL in den Container. Claude im Container sieht dieselben drei Werkzeuge; die Tokens der Seiten bleiben im Windows-Anmeldeinformationsspeicher.

Voraussetzungen: WSL mit laufendem `sshd` (Schlüssel-Anmeldung für deinen WSL-Benutzer), ein Incus-Container, den du verwalten darfst (`incus-admin`), und `claude` im Container. Adminrechte oder `sudo` sind nicht nötig.

Einrichten: im web-vault-Fenster **„Container-Modus ...“** wählen und dem Assistenten folgen. Er prüft die Voraussetzungen, erzeugt einen SSH-Schlüssel und den Verbindungsschlüssel, trägt den Schlüssel in `~/.ssh/authorized_keys` in WSL ein, legt ein Incus-Proxy-Gerät `web-vault` an und trägt den MCP-Server `web-vault` im Container ein (Benutzer-Ebene). Danach startet der Dienst bei der Windows-Anmeldung (Autostart-Wert `web-vault-container`). Der Dienst startet WSL nie selbst; er wartet, bis WSL läuft, und verbindet sich nach einem WSL-Neustart neu. Den Assistenten zweimal auszuführen ist unbedenklich. Zur Fehlersuche: `web-vault container run | stop | status`; das Protokoll liegt in `%LOCALAPPDATA%\web-vault-mcp\container.log`.

Bekannte Grenze: Der Verbindungsschlüssel liegt in der Claude-Konfiguration des Containers. Alles, was dort als dieser Benutzer läuft, kann ihn lesen und die drei Werkzeuge aufrufen (Schreibzugriffe brauchen weiter deine Bestätigung unter Windows). Den Container also zur vertrauenswürdigen Seite zählen.

Entfernen: **„Container-Modus entfernen“** im selben Fenster löscht Proxy-Gerät, MCP-Eintrag, `authorized_keys`-Zeile, Autostart und gespeicherten Schlüssel. Vor dem Deinstallieren von web-vault ausführen; der Deinstaller beendet nur den Dienst und zeigt die Befehle zum manuellen Aufräumen.

Eine Checkliste für den ersten Test auf einem echten Firmenrechner steht in [docs/firmenrechner-container-modus-test.md](docs/firmenrechner-container-modus-test.md).

## Entwicklung

Voraussetzung: Python >= 3.12 (getestet mit 3.14).

```bat
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest -q
```

Den Server einer Entwicklungsinstallation trägt man mit `claude mcp add --scope user web-vault -- C:\ABSOLUTER\PFAD\web-vault-mcp\.venv\Scripts\web-vault.exe serve` ein.

**Rauchtest:** `.venv\Scripts\python scripts\smoke_stdio.py [BEFEHL ARGS...]` startet den Server (ohne Argumente `web-vault.exe serve` aus dem venv) mit einem leeren Test-Schlüsselbund (`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`), führt `initialize` und `tools/list` aus und prüft, dass genau `list_sites`, `web_read`, `web_write` vorhanden sind.

**Setup bauen:** `powershell -File installer\build.ps1` (braucht [Inno Setup 6](https://jrsoftware.org/isinfo.php), z. B. `winget install JRSoftware.InnoSetup`). Das Skript lädt die offiziellen Python-MSI-Pakete von python.org (SHA256 geprüft), entpackt sie ohne Installation, installiert die Abhängigkeiten aus `installer\requirements.txt` (mit Hashes) und baut `dist\web-vault-setup-<version>.exe`. `-SkipInstaller` baut nur `build\app`. Abhängigkeiten aktualisieren: `pip-compile --generate-hashes --strip-extras --allow-unsafe -o installer\requirements.txt installer\requirements.in`.

**Release:** Version in `pyproject.toml` erhöhen, Tag `v<version>` pushen; GitHub Actions testet, baut, installiert probehalber und veröffentlicht Setup und Prüfsumme als Release.

## Bekannte Grenzen

- Das Setup ist nicht signiert (SmartScreen-Warnung beim ersten Start).
- Scheitert die Elicitation selbst mit einem Fehler, entsteht keine Audit-Zeile (gesendet wird dann trotzdem nichts).
- Antworten werden bei 80 000 Zeichen abgeschnitten.
- Nur Token/Passwörter; Anmeldung per Browser (OAuth/SSO) wird noch nicht unterstützt.
- GitHub-GraphQL ist bewusst nicht als Lese-POST vorgesehen.
- Schutz gegen Prozesse desselben Windows-Benutzers nur als Hürde (siehe Bedrohungsmodell).

## Lizenz

MIT, siehe [LICENSE](LICENSE).
