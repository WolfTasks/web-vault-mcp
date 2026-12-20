# web-vault-mcp – Container-Modus – Design

Status: **Freigegeben am 18.12.2026.** Grundlage: `2026-12-12-container-zugriff-notizen.md`,
Test 1 (`firmenrechner-test.md`) und Test 2 (`firmenrechner-tunnel-test-ergebnis.md`).

## Zweck und Warum

Auf Firmenrechnern läuft Claude Code nur in einem Incus-Container, der aus WSL gestartet wird.
Dort kann Claude kein Windows-Programm starten, die stdio-Anbindung geht also nicht. web-vault soll
trotzdem nutzbar sein, und zwar so, dass der Schutz erhalten bleibt, von dem web-vault lebt: Die
Tokens liegen im Windows-Anmeldeinformationsspeicher, den Claude aus dem Container nicht erreicht,
und Schreibzugriffe bestätigt der Mensch.

Test 2 hat den Netzweg bestätigt: Windows-OpenSSH öffnet einen Reverse-Tunnel zu sshd in WSL, ein
Incus-Proxy-Gerät reicht den Port in den Container. Dasselbe Muster nutzt die Firma bereits für
IntelliJ-MCP.

Das Ergebnis von Test 2 stammt vom Rechner des Nutzers. Kollegen können im Detail abweichen
(sshd eingerichtet oder nicht, Benutzernamen, Schlüssel, Containername). Netz und Richtlinien sind
in der Firma einheitlich (GPO, WSL im Modus `nat`, Incus-Standard). Der Modus muss deshalb
**prüfen und anleiten**, statt ein bestimmtes Setup vorauszusetzen.

## Ziele

- Ein optionaler **Container-Modus**: web-vault läuft unter Windows als streamable-HTTP-MCP-Server
  auf `127.0.0.1`, erreichbar aus genau einem Incus-Container.
- Ein **Einrichtungs-Assistent** im Verwaltungsfenster richtet alles ein, was ohne `sudo` geht, und
  sagt bei jedem fehlenden Baustein genau, was zu tun ist.
- Ein **Hintergrunddienst** startet beim Anmelden, betreibt Server und Tunnel und verbindet den
  Tunnel nach Abbrüchen von selbst neu. Er hängt nicht an IntelliJ.
- Der Verbindungsschlüssel gelangt in den Container, ohne in Claudes Gespräch aufzutauchen.
- Der Modus lässt sich im Verwaltungsfenster vollständig wieder entfernen.

## Nicht-Ziele

- WSL-Modus `mirrored`, Bindung an die vEthernet-IP.
- web-vault im Container oder in WSL (dort fehlt der Windows-Speicher, Claude könnte die Tokens lesen).
- Mehrere Container gleichzeitig. Es gibt genau einen Ziel-Container. Wechseln heißt neu einrichten.
- Einbindung in das IntelliJ-Tunnelskript der Firma. web-vault öffnet einen eigenen Tunnel.
- Tray-Symbol. Den Status zeigt das Verwaltungsfenster.
- sshd in WSL einrichten (braucht `sudo`). Der Assistent erkennt das Fehlen und zeigt die Befehle.

## Anti-Ziele

Der Modus ist gescheitert, auch wenn er technisch läuft, wenn:

- sich an der stdio-Anbindung irgendetwas ändert. Sie bleibt Standard, Installer-Aufgabe und
  `claude mcp add`-Eintrag unter Windows bleiben wie sie sind.
- irgendein Schritt Adminrechte braucht.
- der Server auf etwas anderem als Loopback lauscht.
- ein Token, der Verbindungsschlüssel oder ein SSH-Schlüssel in einem Log, in einer Fehlermeldung, im
  Repo oder in Claudes Kontext landet.
- `.ps1`-Skripte nötig sind (GPO erzwingt `RemoteSigned`, `-ExecutionPolicy Bypass` wirkt nicht).
- der Tunnel bei einer Rückfrage hängen bleibt (Passwort, Host-Key).

## Rahmenbedingungen

- Windows 11, OpenSSH-Client von Windows (`ssh.exe`, im Test 9.5p2), keine Adminrechte.
- WSL im Modus `nat`: Die WSL-IP wechselt bei jedem Neustart von WSL. Test 2 hat sich mit
  `Benutzer@WSL-IP` verbunden.
- Benutzer ist in `incus-admin`, darf also Geräte ohne `sudo` anlegen.
- Claude Code im Container (2.1.346) kann `--transport http` und `--header`.
- MCP-SDK 2.3: `MCPServer.streamable_http_app(...)` mit `TransportSecuritySettings`; bei Host
  `127.0.0.1` sind `127.0.0.1:*` und `localhost:*` als Host-Header erlaubt.
- Python ist im Installer mitgeliefert (`%LOCALAPPDATA%\Programs\web-vault-mcp\python`).
  `uvicorn` und `starlette` kommen schon über `mcp` mit, neue Abhängigkeiten braucht es nicht.

## Ansätze

- **A – nur HTTP-Modus, Rest per Anleitung.** Wenig Code. Jeder Kollege macht Tunnel, Proxy-Gerät und
  `claude mcp add` von Hand, der Tunnel hängt am IntelliJ-Skript. Bei uneinheitlichen Setups viele
  Fehlerquellen ohne Diagnose.
- **B – Container-Modus mit Assistent und Hintergrunddienst.** Deutlich mehr Code, für Kollegen fast
  ein Klick, Prüfung mit klarer Meldung je Baustein, Tunnel unabhängig von IntelliJ.
- **C – Dienst ja, Einrichtung als kopierbare Befehle.** Mittelweg; lässt die fehleranfälligen
  Schritte trotzdem beim Nutzer.
- Verworfen (Gespräch vom 18.12.): web-vault als Passwortspeicher **im** Container. Claude hätte dort
  eine Shell unter demselben Benutzer und könnte Speicher und Tokens lesen.

**Gewählt: B** (Entscheidung des Nutzers).

## Architektur

```
Container (Claude Code)            WSL-Distribution                 Windows (eigener Benutzer)
http://127.0.0.1:8765/mcp ─Incus-Proxy─▶ 127.0.0.1:8765 ◀─ssh -R─ web-vault-Dienst: HTTP-Server 127.0.0.1:8765
   Header: Authorization: Bearer …                                 + Tunnel-Wächter (ssh.exe)
                                                                   Tokens + Schlüssel im Anmeldeinformationsspeicher
                                                                   Schreib-Bestätigung: immer Windows-Dialog
```

Ein einziger Windows-Prozess (`pythonw.exe -m web_vault container`) enthält Server und
Tunnel-Wächter. Läuft er nicht, ist der Container-Modus aus.

## Bausteine

### 1. HTTP-Server

- Neuer Unterbefehl `web-vault container` (für Autostart und Fehlersuche; `serve` bleibt stdio und
  unverändert).
- Nutzt `create_server()` unverändert, also dieselben Werkzeuge, dieselbe Bestätigung, dasselbe
  Audit-Log. Transport: streamable HTTP unter `/mcp`, gebunden an `127.0.0.1:<Port>`.
- **Bearer-Pflicht:** eine Middleware vor `/mcp` vergleicht `Authorization: Bearer <Schlüssel>` in
  konstanter Zeit. Fehlt oder falsch: 401, ohne Details.
- **Host-Prüfung:** erlaubt `127.0.0.1:<Port>` und `localhost:<Port>`, sonst 421 (Schutz gegen
  DNS-Rebinding). Origin: fehlend oder einer dieser beiden Hosts.
- **`/ok`** ohne Schlüssel: antwortet 200 mit `web-vault ok` und nichts weiter. Dient der Diagnose
  (`000` = Weg zu, `401` = Schlüssel, `421` = Host-Header).
- **Port:** Standard 8765, im Assistenten einstellbar. Ist der Port unter Windows belegt, beendet sich
  der Dienst mit einer Meldung im Log; das Verwaltungsfenster zeigt sie an. Das verhindert auch eine
  zweite Instanz.
- Schreib-Bestätigung: immer der Windows-Dialog, nie die Rückfrage im Chat (Elicitation). Geändert nach
  dem Test auf echtem WSL: Ein Prozess im Container kann den Schlüssel lesen, Elicitation ankündigen und
  sich die Freigabe selbst erteilen. Der Dienst läuft im Sitzungskontext des Benutzers, der Dialog
  erscheint also.

### 2. Tunnel-Wächter

- Startet `ssh.exe` als Kindprozess:
  `ssh -N -T -R 127.0.0.1:<Port>:127.0.0.1:<Port> -i <web-vault-Schlüssel> -o IdentitiesOnly=yes
  -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3
  -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=<web-vault-Ordner>\known_hosts
  <WSL-Benutzer>@<WSL-IP>`
- Eigene `known_hosts` im web-vault-Ordner: Die WSL-IP wechselt, und das `known_hosts` des Nutzers
  bleibt unberührt. *Builder:* Da sich die IP ändert, aber der Host-Key bleibt, `HostKeyAlias=web-vault-wsl`
  setzen, damit `accept-new` nur beim ersten Mal greift und ein geänderter Schlüssel abgelehnt wird.
- Der WSL-Benutzer ist der Standardbenutzer der Distribution (`wsl.exe -d <Distro> -- whoami`), ermittelt
  bei der Einrichtung und in `container.json` gespeichert. Er muss nicht dem Windows-Benutzer entsprechen.
- **Vor jedem Verbindungsversuch** prüft der Wächter mit `wsl.exe -l --running -q`, ob die
  Distribution läuft. Er startet WSL nie selbst. Läuft sie, holt er IP (`hostname -I`, erste Adresse)
  per `wsl.exe -d <Distro> -- …` neu.
- Neuverbinden mit wachsender Pause (2 s, verdoppelt bis 60 s), zurück auf 2 s nach einer Verbindung,
  die länger als 60 s hielt.
- Zustand für das Verwaltungsfenster: `verbunden`, `WSL läuft nicht`, `Verbindung abgelehnt`,
  `Port in WSL belegt` (ExitOnForwardFailure), `Schlüssel abgelehnt`. Stderr von ssh wird dafür
  ausgewertet und gekürzt ins Log geschrieben.
- Beim Beenden des Dienstes wird `ssh.exe` mit beendet (Job-Objekt oder explizites Beenden).

### 3. SSH-Schlüssel nur für web-vault

- Der Assistent erzeugt `%LOCALAPPDATA%\web-vault-mcp\ssh\id_ed25519` mit `ssh-keygen -t ed25519 -N ""`.
  Der Schlüssel des Nutzers wird nicht verwendet und nicht verändert.
- Eintrag in `~/.ssh/authorized_keys` der WSL (per `wsl.exe`, ohne `sudo`), eingeschränkt:
  `restrict,port-forwarding,permitlisten="127.0.0.1:<Port>" ssh-ed25519 … web-vault`
  Der Schlüssel kann damit nur diesen einen Port weiterleiten, keine Shell, nichts sonst.
  Idempotent: eine vorhandene Zeile mit Kommentar `web-vault` wird ersetzt.
  `~/.ssh` und `authorized_keys` bekommen die Rechte 700/600, falls neu angelegt.
- *Builder:* Windows-OpenSSH prüft die Dateirechte des privaten Schlüssels. Der Ordner unter
  `%LOCALAPPDATA%` gehört dem Benutzer; falls ssh trotzdem ablehnt, die ACL auf den Benutzer
  beschränken (geht ohne Admin).

### 4. Verbindungsschlüssel (Bearer)

- 32 Zufallsbytes (`secrets.token_urlsafe`), gespeichert im Windows-Anmeldeinformationsspeicher unter
  einem eigenen Eintrag neben den Seiten.
- Weg in den Container: Der Assistent ruft
  `wsl.exe -d <Distro> -- incus exec <CT> -- su - <Benutzer> -c 'claude mcp add
  --transport http --scope user web-vault http://127.0.0.1:<Port>/mcp --header "Authorization: Bearer …"'`
  auf. `su -` sorgt für HOME und PATH des Benutzers, damit `claude` gefunden wird und die
  Konfiguration im richtigen `~/.claude.json` landet. Der Schlüssel taucht nie in Claudes Gespräch auf. *Builder:* Den Schlüssel per stdin oder
  Umgebungsvariable an eine kleine `sh -c`-Zeile geben statt in der Kommandozeile von `wsl.exe`, damit
  er nicht in der Windows-Prozessliste steht.
- **Bekannte Grenze:** Der Schlüssel steht danach in der Claude-Konfiguration im Container. Claude im
  Container kann ihn lesen. Er schützt vor anderen Programmen unter Windows und im Container, nicht vor
  Claude selbst. Der eigentliche Schutz bleibt: Tokens nicht erreichbar, Schreiben nur mit Bestätigung.

### 5. Incus-Proxy-Gerät

`incus config device add <CT> web-vault proxy listen=tcp:127.0.0.1:<Port>
connect=tcp:127.0.0.1:<Port> bind=instance` per `wsl.exe`. Existiert ein Gerät `web-vault`, wird es
ersetzt. Gleiche Form wie das IntelliJ-Gerät der Firma.

### 6. Einrichtungs-Assistent (Verwaltungsfenster)

Neue Schaltfläche **„Container-Modus …“** im Hauptfenster, daneben eine Statuszeile
(`Container-Modus: aus` / `läuft, Tunnel verbunden` / `läuft, WSL läuft nicht` / Fehlertext).

Der Assistent ist ein Dialog mit einer Prüfliste. Jede Zeile zeigt ✓, ✗ oder „wird eingerichtet“;
bei ✗ steht darunter, was zu tun ist, mit kopierbarem Befehl.

```
Container-Modus einrichten
  WSL-Distribution:  [Ubuntu      v]     Container: [dev-ct  v]
  Benutzer im Container: [user1000 v]    Port: [8765]
  ─────────────────────────────────────────────────────────
  ✓ ssh.exe vorhanden
  ✓ WSL-Distribution läuft
  ✗ sshd in WSL läuft nicht
      In WSL ausführen:  sudo apt install openssh-server && sudo systemctl enable --now ssh
  ✓ incus erreichbar, Container läuft
  ✓ Claude Code im Container gefunden
  ✓ Port 8765 frei (Windows und WSL)
  ─────────────────────────────────────────────────────────
                       [Erneut prüfen]  [Einrichten]  [Schließen]
```

**Prüfungen** (alle über `wsl.exe -d <Distro> -- …`, nichts mit `sudo`):

1. `ssh.exe` im PATH.
2. Distribution vorhanden und läuft (`wsl.exe -l -q`, `-l --running -q`). Läuft sie nicht: Hinweis,
   WSL zu starten; der Assistent startet sie nicht ungefragt.
3. sshd aktiv (`systemctl is-active ssh` oder `sshd`).
4. `incus` vorhanden, Benutzer darf es nutzen, Containerliste (`incus list status=running -c n -f csv`).
5. Benutzer im Container: Vorschlag ist UID 1000 (`getent passwd 1000`), änderbar.
6. `claude` für diesen Benutzer im Container auffindbar.
7. Port frei unter Windows und in WSL (`ss -ltn`).

**Einrichten** (erst, wenn alle Prüfungen grün sind), in dieser Reihenfolge, jeder Schritt idempotent:

1. SSH-Schlüssel erzeugen (falls nicht vorhanden).
2. `authorized_keys` in WSL ergänzen.
3. Verbindungsschlüssel erzeugen und speichern.
4. Proxy-Gerät anlegen.
5. `claude mcp add` im Container (vorher `claude mcp remove web-vault`, Fehler dabei ignorieren).
6. Einstellungen speichern (Distro, Container, Benutzer, Port) in
   `%LOCALAPPDATA%\web-vault-mcp\container.json` (keine Geheimnisse).
7. Autostart eintragen: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, Wert `web-vault-container`
   → `pythonw.exe -m web_vault container`.
8. Dienst starten.
9. **Abschlusstest** aus dem Container: `/ok` → 200, `/mcp` ohne Schlüssel → 401. Werkzeug: `curl`,
   sonst `python3`, sonst Hinweis, dass nur der Tunnel geprüft wurde.

Schlägt ein Schritt fehl, bleibt der Dialog offen und zeigt den Schritt und die Meldung (bereinigt).

**„Container-Modus entfernen“** im selben Dialog: Dienst beenden, Autostart löschen, Proxy-Gerät
entfernen, `claude mcp remove` im Container, `web-vault`-Zeile aus `authorized_keys`, SSH-Schlüssel,
`known_hosts` und Verbindungsschlüssel löschen, `container.json` löschen. Schritte, die WSL brauchen,
werden übersprungen und gemeldet, wenn WSL nicht läuft.

### 7. Installer

- Keine neue Aufgabe; der Container-Modus wird nur im Verwaltungsfenster eingerichtet.
- Deinstallation: Dienst beenden und Autostart-Eintrag entfernen. Aufräumen in WSL und Container
  macht der Deinstaller nicht; er weist darauf hin, vorher „Container-Modus entfernen“ zu nutzen.
  *(Meine Entscheidung: Der Deinstaller soll nicht in WSL eingreifen.)*

## Protokoll

`%LOCALAPPDATA%\web-vault-mcp\container.log`, rotierend (z. B. 1 MB × 3): Start, Stopp, Tunnelzustand,
Port-Konflikte, gekürzter ssh-stderr. Nie Schlüssel, Header oder Anfrageinhalte. Das bestehende
Audit-Log für Schreibzugriffe gilt unverändert.

## Sprache

Alle neuen Texte über das bestehende `i18n`-Modul, Deutsch und Englisch.

## Tests

- **Unit:** Bearer-Middleware (fehlt, falsch, richtig), Host/Origin-Prüfung, `/ok`; Bau der
  ssh-Kommandozeile; Neuverbindungs-Logik mit falschem `ssh`-Prozess und falscher Uhr; Auswertung von
  ssh-stderr in Zustände; jeder Assistenten-Schritt mit einem falschen `wsl.exe`-Runner (Erfolg,
  Fehler, Idempotenz); `authorized_keys`-Bearbeitung; Entfernen.
- **Integration lokal:** Dienst ohne Tunnel starten, ein MCP-Client über HTTP mit Schlüssel ruft
  `list_sites` auf.
- **Manuell auf dem Firmenrechner:** Einrichtung von null, Abschlusstest, Claude im Container nutzt
  `web_read` und `web_write` (Bestätigung erscheint), WSL neu starten (neue IP, Tunnel kommt wieder),
  parallel zum IntelliJ-Tunnel, Entfernen. Eine Checkliste dafür kommt nach `docs/`.

## Dem Builder überlassen

- Aufteilung in Module (Vorschlag: `container/server.py`, `container/tunnel.py`, `container/setup.py`,
  `container/wsl.py` als dünne, austauschbare Hülle um `wsl.exe`).
- Wie der Dienst Server und Wächter zusammen betreibt (uvicorn in einem Thread oder asyncio).
- Wie das Verwaltungsfenster den Status abfragt (`/ok` plus eine kleine Zustandsdatei oder ein
  zusätzlicher Status in `/ok` nur für Loopback ohne Daten).
- Kodierung der `wsl.exe`-Ausgabe (UTF-16 bei `wsl -l`).
- Zeitlimits für jeden `wsl.exe`-Aufruf.

## Offene Punkte für spätere Versionen

- Berechtigungen (`allow`/`deny`) für web-vault in `~/.claude/settings.json` im Container vorschlagen.
- Mehrere Container.
- Verhalten, wenn WSL bei Leerlauf herunterfährt: Der Wächter wartet nur; ob das im Alltag stört,
  zeigt der manuelle Test.
