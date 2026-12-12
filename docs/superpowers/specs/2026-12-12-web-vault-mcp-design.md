# web-vault-mcp – Design

Stand: 2026-12-12 · Status: Entwurf zur Freigabe

## Zweck und Warum

Claude Code soll auf geschützte Websites zugreifen können – vor allem Jira, Confluence und Git-Plattformen –, um Informationen zu sammeln und Jira-Tickets zu pflegen (anlegen, kommentieren, Status ändern). Die Zugangsdaten (Tokens, Passwörter) sollen dabei **nie in Claudes Kontext** gelangen. Ein lokaler MCP-Server hält die Zugangsdaten, führt die Anfragen im Auftrag von Claude aus und gibt nur die Ergebnisse zurück.

Nutzer: Wolfgang, Windows 11, Claude Code (CLI). Einzelplatz, ein Benutzer.

## Ziele

- Claude kann über benannte Seiten (z. B. `firmen-jira`) REST-APIs lesen und – mit Rückfrage – schreiben.
- Zugangsdaten werden nie an Claude zurückgegeben, nie in einer Klartextdatei gespeichert und nur an die Adresse der eigenen Seite gesendet.
- Neue Seiten kommen per Konfiguration dazu, ohne Code.
- Lesen läuft ohne Rückfrage. Jedes Schreiben bestätigt Wolfgang ausdrücklich, und zwar über eine Abfrage des Servers selbst, unabhängig von Claude Codes Berechtigungsmodus (auch im Auto- oder Bypass-Modus).
- Pro Seite ein Schalter „nur lesen“.

## Nicht-Ziele (erste Version)

- Browser-Login (Formular, Entra/SSO, 2FA, Session-Cookies). Vorgesehen als spätere Erweiterung, falls eine Seite ohne Token auskommen muss.
- Eigene Werkzeuge pro Plattform (`jira_suchen` …).
- Feingranulare Schreibregeln (z. B. „nur Projekt ABC kommentieren“).
- OAuth-Flows, Mehrbenutzerbetrieb, Betrieb auf einem Server.

## Anti-Ziele (wäre ein Fehlschlag, auch wenn es „funktioniert“)

- Ein Geheimnis erscheint in einer Tool-Antwort, Fehlermeldung, Log-Datei oder in Claudes Kontext.
- Ein Geheimnis wird an einen anderen Host als den der eigenen Seite gesendet (auch nicht über Redirects).
- Claude kann ohne Rückfrage an dich schreibende Anfragen ausführen.
- Eine Seite mit „nur lesen“ lässt sich trotzdem ändern.

## Bedrohungsmodell

Geschützt wird gegen:
- versehentliches Einbringen von Geheimnissen in Claudes Kontext (und damit Transkripte),
- Prompt-Injection aus abgerufenen Inhalten, die Claude dazu bringen will, Zugangsdaten an fremde Adressen zu schicken oder ungefragt zu schreiben.

Nicht vollständig geschützt wird gegen ein absichtlich bösartiges Programm, das als derselbe Windows-Benutzer läuft: Der Windows-Anmeldeinformationsspeicher ist für jeden Prozess desselben Benutzers lesbar, also theoretisch auch für ein Skript, das Claude per Bash startet. Dagegen helfen nur Deny-Regeln in Claude Code als Hürde (siehe Integration) – eine echte Trennung bräuchte einen eigenen Windows-Benutzer.

**Entscheidung Wolfgang:** Erste Version läuft unter dem eigenen Windows-Benutzer mit Anmeldeinformationsspeicher + Deny-Regeln. Ein eigener Windows-Benutzer bzw. Dienst ist eine mögliche spätere Erweiterung; der Code soll Speicher und Server so trennen, dass das später machbar bleibt.

## Rahmenbedingungen

- Windows 11, Claude Code startet den Server per stdio.
- Ziele und Anmeldearten:

| Seite | Anmeldung durch den Server |
|---|---|
| Firmen-Jira (Data Center, selbst gehostet, Entra-SSO im Browser) | Personal Access Token, `Authorization: Bearer <PAT>`. Token hat volle Benutzerrechte (keine Einschränkung in eurer Version möglich). |
| Atlassian Cloud (Kundeninstanzen, `*.atlassian.net`) | Basic: E-Mail + API-Token. Ein Eintrag pro Kundeninstanz. |
| GitHub / GitLab | Bearer-Token (GitLab alternativ Header `PRIVATE-TOKEN`). |
| Wrike | Bearer (Permanent Access Token) – vorgesehen, Verfügbarkeit noch ungeprüft. |

- Firmen-Jira kann ein internes Zertifikat verwenden: TLS-Prüfung über den Windows-Zertifikatsspeicher (z. B. Paket `truststore`), optional pro Seite eine eigene CA-Datei.
- Proxy (*Entscheidung Claude*): Umgebungsvariablen `HTTP(S)_PROXY` werden beachtet, zusätzlich optional pro Seite ein fester `proxy`. Windows-/PAC-Proxy-Erkennung erst, falls nötig.

## Gewählte Bauweise

**Erwogen:**
- **A – Allgemeiner API-Zugang (gewählt):** zwei Werkzeuge, `web_read` und `web_write`, auf benannte Seiten. Claude kennt die REST-APIs selbst. Neue Seite = neuer Konfigurationseintrag. Kleiner, prüfbarer Server. Nachteil: Claude muss API-Pfade richtig treffen.
- **B – Werkzeuge pro Plattform:** besser geführt, lesbarere Rückfragen, aber Code pro Plattform und Aktion; widerspricht „weitere Seiten einfach ergänzen“.
- **Verworfen – lokaler HTTP-Proxy für curl:** Claude Codes Rückfrage könnte nicht mehr zwischen Lesen und Schreiben unterscheiden, Domainbindung schwerer durchzusetzen.

Wolfgang hat A gewählt, ebenso: Lesen frei, Schreiben nur mit Rückfrage, Nur-lesen-Schalter pro Seite. Nach dem Builder-Check zusätzlich: Die Rückfrage stellt der Server selbst (siehe „Bestätigung vor dem Schreiben“), weil Claude Codes eigene Abfrage im Auto-Modus oder nach „nicht mehr fragen“ entfällt.

**Technik (Entscheidung Claude):** Python ≥ 3.12, offizielles MCP-SDK (`mcp`, FastMCP), `httpx`, `keyring` (Windows Credential Manager), `truststore`. Installation als Tool mit `uv`.

## Aufbau

### Seiten-Einträge (Konfiguration und Geheimnis zusammen)

*Entscheidung Claude (aus Builder-Check):* Es gibt **keine** Konfigurationsdatei. Eine Klartextdatei könnte Claude mit seinen normalen Werkzeugen ändern (z. B. per Prompt-Injection `base_url` auf einen fremden Host setzen oder `read_only` abschalten) – die Domainbindung würde dann gegen die manipulierte Adresse prüfen. Deshalb liegt jeder Seiten-Eintrag vollständig im Windows-Anmeldeinformationsspeicher (`keyring`, Dienst `web-vault-mcp`, Schlüssel = Seitenname, Wert = JSON) und wird nur über die CLI geändert. Ein Index-Eintrag listet die Seitennamen.

```json
{
  "base_url": "https://jira.firma.de",
  "auth": "bearer",
  "description": "Firmen-Jira (Data Center)",
  "read_only": false,
  "read_post_paths": ["/rest/api/2/search"],
  "username": null,
  "header_name": null,
  "ca_file": null,
  "proxy": null,
  "secret": "…"
}
```

- `auth`: `bearer | basic | header`; `username` nur bei basic (kein Geheimnis); `header_name` nur bei `header` (z. B. `PRIVATE-TOKEN`).
- `secret` verlässt den Server nie: nicht in Antworten, Logs, Fehlermeldungen, `web-vault list`.

### Verwaltung (CLI, nur durch Wolfgang)

Befehl `web-vault` in einem eigenen Terminal (nicht über Claude, nicht über `!` in Claude Code):

- `web-vault add <name> --url … --auth bearer|basic|header [--user …] [--header-name …] [--read-only] [--description …]` – fragt das Geheimnis verdeckt ab (`getpass`).
- `web-vault set-secret <name>` – Token erneuern.
- `web-vault remove <name>`, `web-vault list` (ohne Geheimnisse), `web-vault test <name>` (eine GET-Anfrage auf `base_url`, zeigt nur Status).
- `web-vault serve` – startet den MCP-Server (stdio); so trägt Claude Code ihn ein.

### MCP-Werkzeuge

1. **`list_sites()`** → Name, Host, Beschreibung, Anmeldeart, `read_only`. Keine Geheimnisse.
2. **`web_read(site, path, query?, headers?, body?)`** → `GET`; `POST` nur auf Pfade aus `read_post_paths` der Seite (lesende Such-Endpunkte, z. B. Jira `/rest/api/2/search`, Confluence-CQL-Suche). *Entscheidung Claude:* Die CLI bietet bei `add` passende Vorschläge je Plattform an; GitHub-GraphQL (`/graphql`) wird **nicht** vorgeschlagen, weil derselbe Endpunkt auch Änderungen (Mutations) ausführt.
3. **`web_write(site, method, path, body?, query?, headers?)`** → `POST | PUT | PATCH | DELETE`. Wird bei `read_only = true` mit klarer Meldung abgelehnt, ohne Anfrage.

`site` ist immer ein konfigurierter Name, nie eine URL.

### Bestätigung vor dem Schreiben (Entscheidung Wolfgang)

Vor jeder Anfrage über `web_write` fragt der Server selbst nach:

1. **MCP-Elicitation**, wenn der Client sie unterstützt: Claude Code zeigt Wolfgang eine Bestätigung mit Seite, Methode, vollständigem Pfad samt Query und dem Body (bei Bedarf gekürzt, mit Größenangabe). Nur „Bestätigen“ führt aus. „Ablehnen“, „Abbrechen“ oder keine Antwort führen nicht aus.
2. **Ausweichweg:** Unterstützt der Client keine Elicitation, öffnet der Server einen nativen Windows-Dialog (z. B. `MessageBoxW` über `ctypes`, ohne zusätzliche Abhängigkeit) mit denselben Angaben und dem Standardknopf „Nein“.
3. Lässt sich keine der beiden Abfragen zeigen, wird nicht geschrieben (fail closed) und Claude bekommt eine klare Meldung.

Der Body in der Abfrage wird genauso geschwärzt wie Antworten. Die Entscheidung wird im Audit-Log festgehalten. Claude Codes eigene Berechtigungsabfrage für `web_write` darf zusätzlich bestehen bleiben; der Schutz hängt aber nicht von ihr ab.

### Regeln für jede Anfrage

- **Domainbindung:** `path` ist relativ. Abgelehnt werden absolute URLs, Schemata, `//`-Präfixe, Backslashes und Pfade, die nach Normalisierung (`..`, Prozent-Kodierung) aus dem Basispfad herausführen. Die fertige URL muss Schema, Host und Port von `base_url` haben.
- **Redirects:** nicht automatisch folgen. Bei gleicher Herkunft (Schema/Host/Port) folgt der Server bis zu 5 Redirects mit Anmeldung; andere Redirects werden nicht verfolgt, sondern Status und Ziel-URL zurückgegeben.
- **Header:** Claude darf nur unkritische Header setzen (Allowlist z. B. `Accept`, `Content-Type`, `X-Atlassian-Token`, `X-GitHub-Api-Version`). `Authorization`, `Cookie`, `Proxy-Authorization` und der konfigurierte Token-Header sind gesperrt.
- **Body bei `web_write`:** JSON-Objekt oder Text; `Content-Type` wird bei JSON automatisch gesetzt.

### Antworten an Claude

- Status, ausgewählte Antwort-Header (`Content-Type`, `Location`, Paginierungs-Header wie `Link`), Body als Text.
- `Set-Cookie` und alle anmeldungsbezogenen Header werden entfernt.
- **Schwärzen:** Vor der Rückgabe werden alle bekannten Geheimnisse der Seite in Body und Headern durch `[REDACTED]` ersetzt – im Klartext, Base64 (auch `user:token` für Basic) und URL-kodiert.
- Größenlimit (Vorschlag 200 KB Text); darüber wird gekürzt mit Hinweis, wie weiter paginiert werden kann.
- Binärinhalte werden nicht zurückgegeben, nur Typ und Größe.
- Fehler: Bei 401/403 Hinweis „Token ungültig oder abgelaufen – `web-vault set-secret <site>` im Terminal ausführen“. Netzwerk-/TLS-Fehler ohne Geheimnisse in der Meldung.

### Integration in Claude Code

- Eintrag im Benutzer-Scope: `claude mcp add --scope user web-vault -- web-vault serve`.
- Berechtigungen in `~/.claude/settings.json`: `allow` für `mcp__web-vault__list_sites` und `mcp__web-vault__web_read`; `web_write` bleibt in Claude Code auf Nachfrage (zusätzlich zur Server-Bestätigung).
- Deny-Regeln als Hürde gegen das Auslesen des Anmeldeinformationsspeichers, z. B. `Bash(cmdkey:*)`, PowerShell-Zugriffe auf `CredentialManager`/`vaultcmd`, Python-Aufrufe mit `keyring`. Die genaue Liste ermittelt der Builder; die README dokumentiert sie. Das Ändern dieser Einstellungen bleibt Wolfgangs Schritt.

### Protokoll

Jede Schreibanfrage wird lokal protokolliert (Zeit, Seite, Methode, Pfad, Status) in `%LOCALAPPDATA%\web-vault-mcp\audit.log`, ohne Bodies und ohne Geheimnisse.

## Tests (Pflicht)

pytest mit gemocktem HTTP (`respx`): Domainbindung inkl. Pfad-Tricks, Redirect-Verhalten, Header-Sperre, Schwärzen (alle Kodierungen), Nur-lesen-Sperre, `read_post_paths`, Schreib-Bestätigung (bestätigt / abgelehnt / abgebrochen / nicht anzeigbar → kein Request), keine Geheimnisse in Fehlermeldungen und Logs, CLI-Ablauf mit Fake-Keyring.

## Dem Builder überlassen

Projektstruktur, Paketierung, genaue Limits, Format der Tool-Antworten im Detail, Formulierung der Werkzeugbeschreibungen (sie sollen Claude erklären, dass `site` ein Name ist und welche APIs typisch sind).
