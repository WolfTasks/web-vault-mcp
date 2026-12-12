# web-vault-mcp – Installer und Verwaltungsfenster – Design

Stand: 2026-12-12 · Status: Entwurf zur Freigabe

## Zweck und Warum

Heute braucht web-vault-mcp eine Python-Installation, ein venv, `pip install` und `claude mcp add` mit absolutem Pfad. Seiten werden im Terminal mit langen `web-vault add …`-Befehlen angelegt. Das soll einfacher werden:

1. **Ein Verwaltungsfenster**, in dem man Seiten und ihre Token anlegt, ändert, testet und entfernt, ohne Kommandozeile.
2. **Ein Installer** (`web-vault-setup.exe`), der ohne vorhandenes Python funktioniert.

Reihenfolge: Zuerst testet Wolfgang es selbst, danach wird es öffentlich über GitHub-Releases veröffentlicht. Der Test-Stand hat schon dieselbe Form wie das spätere Release, damit nichts doppelt gebaut wird.

Nutzer nach der Veröffentlichung: beliebige Windows-Nutzer von Claude Code, ohne Python-Kenntnisse und ohne die README gelesen zu haben.

## Ziele

- Setup-Datei als GitHub-Release-Asset; Installation pro Benutzer, ohne Adminrechte, ohne vorinstalliertes Python.
- Startmenü-Eintrag „web-vault“ öffnet das Verwaltungsfenster.
- Das Fenster kann alles, was die CLI heute kann: anlegen, bearbeiten, Token ersetzen, testen, entfernen, auflisten.
- Vorlagen (Jira DC, Jira Cloud, Confluence, GitHub, GitLab, Wrike) füllen Anmeldeart und Lese-POST-Pfade vor.
- Der Installer kann web-vault in Claude Code eintragen (`claude mcp add`), wenn der Nutzer das möchte.
- Release-Build läuft automatisch in GitHub Actions beim Setzen eines Tags `v*`; derselbe Build läuft lokal für Wolfgangs Test.
- Die bestehende CLI bleibt vollständig erhalten.

## Nicht-Ziele

- Code-Signatur (wird vor der Veröffentlichung separat entschieden; bis dahin warnt SmartScreen „Unbekannter Herausgeber“).
- Automatische Updates; Aktualisieren = neue Setup-Datei darüber installieren.
- Installation für alle Benutzer / Verteilung per MSI oder winget.
- macOS/Linux.
- Änderungen an `~/.claude/settings.json` (Berechtigungen, Deny-Regeln) durch den Installer.
- Neue Anmeldearten (Browser-Login/OAuth).

## Anti-Ziele

- Ein Token wird im Fenster angezeigt, in eine Datei, ein Log, die Zwischenablage oder eine Kommandozeile geschrieben, oder an Claude übergeben.
- Das Fenster umgeht Prüfungen, die die CLI macht (https-Pflicht, Proxy ohne Zugangsdaten, Token-Mindestlänge usw.).
- Virenscanner melden die installierten Dateien (darum kein PyInstaller, siehe Ansätze).
- Deinstallieren oder Aktualisieren löscht ungefragt gespeicherte Seiten.
- Der Installer schreibt still Einstellungen von Claude Code um.

## Rahmenbedingungen

- Windows 10/11, x64.
- Zugangsdaten liegen weiter im Windows-Anmeldeinformationsspeicher (`keyring`, Dienst `web-vault-mcp`); Format unverändert. Eine Installation per Setup sieht dieselben Seiten wie eine per venv.
- Alle Validierung bleibt in `Site` (`site.py`) und der Token-Prüfung (`_ask_secret` in `cli.py`); das Fenster ruft dieselbe Logik auf.
- Python-Version im Paket: 3.14.x, fest gepinnt (getestet mit 3.14).
- Abhängigkeiten im Paket fest gepinnt (Lock-Datei), damit Releases reproduzierbar sind.

## Ansätze

Betrachtet (Entscheidung: **A**, von Wolfgang gewählt):

- **A) Mitgeliefertes offizielles Python + Inno Setup.** Das Setup enthält eine relokierbare Python-Distribution von python.org/PSF mit unserem Paket. Claude Code startet das echte, PSF-signierte `python.exe`. Kaum Virenscanner-Fehlalarme, schneller Start. Etwas mehr Build-Skript, ca. 30–40 MB.
- **B) PyInstaller-Exe + Inno Setup.** Einfachster Build, aber PyInstaller-Exes werden häufig fälschlich von Defender gemeldet – für ein Werkzeug, das den Anmeldeinformationsspeicher liest, abschreckend.
- **C) PowerShell-Installationsskript mit uv.** Kaum Aufwand, aber keine Setup-Datei, und „Skript aus dem Internet ausführen“ ist für ein Sicherheitswerkzeug die falsche Botschaft.

Fenster-Technik (Entscheidung von Claude): **tkinter/ttk**, weil es in Python enthalten ist und keine neue Abhängigkeit braucht. Alternativen (Qt, Web-Oberfläche) bringen große Abhängigkeiten bzw. einen lokalen Webserver, ohne für dieses kleine Formular etwas zu gewinnen.

## Verwaltungsfenster

Start: Startmenü-Eintrag (`pythonw.exe -m web_vault gui`, kein Konsolenfenster) oder `web-vault gui`.

```
┌ web-vault ──────────────────────────────────────────────┐
│ Name        Adresse                 Anmeldung  Nur Lesen │
│ jira        jira.firma.example      bearer               │
│ confluence  confluence.firma…       bearer     ja        │
│                                                          │
│ [Neu] [Bearbeiten] [Token ersetzen] [Testen] [Entfernen] │
└──────────────────────────────────────────────────────────┘
```

**Neu / Bearbeiten** (ein Dialog):

```
 Vorlage      [Jira Data Center ▾]   (keine, Jira DC, Jira Cloud, …)
 Name         [jira              ]   a–z, 0–9, '-'
 Adresse      [https://…         ]
 Anmeldeart   (•) Bearer ( ) Basic ( ) eigener Header
 Benutzer     [                  ]   nur bei Basic
 Header-Name  [                  ]   nur bei eigenem Header
 Token        [●●●●●●●●          ]   bei Bearbeiten: leer = unverändert
 Beschreibung [                  ]
 ☐ Nur lesen
 ▸ Erweitert: Proxy · CA-Datei (Datei wählen…) · Lese-POST-Pfade (eine Zeile je Pfad)
                                         [Abbrechen] [Speichern]
```

Verhalten:
- Vorlage setzt Anmeldeart, Lese-POST-Pfade und einen Hinweistext (z. B. „Jira Cloud: E-Mail als Benutzer, API-Token als Token“). Vorlagen und Pfade kommen aus derselben Tabelle wie `--preset` der CLI (gemeinsam genutzt, nicht kopiert).
- Felder, die zur Anmeldeart nicht passen, sind ausgegraut.
- Speichern validiert über `Site` und die Token-Prüfung; Fehler erscheinen deutsch am Dialog, der Dialog bleibt offen, eingegebene Werte bleiben stehen.
- Name ist beim Bearbeiten nicht änderbar (Umbenennen = neu anlegen und alte entfernen).
- Das Token-Feld ist immer maskiert, hat keine „Anzeigen“-Funktion und wird beim Bearbeiten nie vorbefüllt. Kopieren aus dem Feld ist unterbunden. Nach Speichern/Abbrechen wird das Feld geleert.
- Neu mit vorhandenem Namen: Fehlermeldung, nichts wird überschrieben.

**Token ersetzen:** kleiner Dialog mit nur dem maskierten Token-Feld.

**Testen:** führt wie `web-vault test` ein `GET /` aus, im Hintergrund-Thread (Fenster friert nicht ein), zeigt Status und ggf. Hinweis.

**Entfernen:** Rückfrage „Seite 'x' wirklich entfernen?“, Vorgabe Nein.

## Installer

- Inno Setup, Ausgabe `web-vault-setup-<version>.exe`.
- Ziel: `%LOCALAPPDATA%\Programs\web-vault-mcp\` (ohne Admin, `PrivilegesRequired=lowest`).
- Inhalt: `python\` (Python-Distribution inkl. tkinter und unserem Paket mit Abhängigkeiten in `site-packages`), Lizenz, README.
- Startmenü: „web-vault“ (Verwaltungsfenster), „web-vault deinstallieren“.
- Letzte Seite, Option „In Claude Code eintragen“: nur angeboten, wenn `claude` im PATH gefunden wird; standardmäßig angehakt. Führt aus:
  `claude mcp add --scope user web-vault -- "<Ziel>\python\python.exe" -m web_vault serve`
  Ist `web-vault` dort schon eingetragen (Aktualisierung), wird es entfernt und neu eingetragen, damit der Pfad stimmt. Schlägt der Aufruf fehl, zeigt der Installer den Befehl zum Selbstausführen an; die Installation gilt trotzdem als erfolgreich.
- Letzte Seite, Option „Verwaltungsfenster öffnen“ (angehakt).
- Hinweis auf der letzten Seite: Berechtigungen (`allow` für `list_sites`/`web_read`) setzt man selbst; Link auf den README-Abschnitt.
- Aktualisieren: neue Version über die alte installieren; gespeicherte Seiten bleiben (liegen im Anmeldeinformationsspeicher).
- Deinstallieren: entfernt die Programmdateien und den Claude-Code-Eintrag (`claude mcp remove --scope user web-vault`, falls vorhanden). Frage „Auch alle gespeicherten Seiten und Token löschen?“, Vorgabe Nein. Ja ruft `python -m web_vault purge` (neuer interner Befehl: entfernt alle Einträge des Dienstes `web-vault-mcp`) vor dem Löschen der Dateien auf.

## Python-Distribution im Paket

Die „embeddable“-ZIP von python.org enthält **kein tkinter**. Darum als Basis das offizielle NuGet-Paket `python` (PSF, relokierbar, ohne Installer, mit `tkinter`, `_tkinter.pyd`, Tcl/Tk und `pythonw.exe`). Der Builder prüft beim ersten Bau, dass `import tkinter` und `pythonw.exe` darin funktionieren; falls nicht, Tcl/Tk aus dem regulären Installer-Layout ergänzen.

Abhängigkeiten werden beim Build mit dem gebündelten Python in dessen `Lib\site-packages` installiert, aus einer gepinnten Lock-Datei (Hashes), danach das eigene Paket (nicht editierbar).

## Neue Einstiegspunkte im Code

- `src/web_vault/__main__.py`: `python -m web_vault …` = CLI (`serve`, `gui`, `purge` usw.).
- `web-vault gui`: öffnet das Fenster.
- `web-vault purge`: löscht alle Seiten (mit Bestätigung im Terminal; `--yes` für den Uninstaller).
- `src/web_vault/gui.py`: das Fenster. Die Formularlogik (Eingaben → `Site`, Vorlagen anwenden, welche Felder aktiv sind, Fehlertexte) liegt in reinen Funktionen/Klassen ohne tkinter (z. B. `src/web_vault/forms.py`) und ist unit-getestet. Die tkinter-Schicht ist dünn.
- Gemeinsame Teile aus `cli.py` (Vorlagen, Token-Prüfung) wandern in ein Modul, das CLI und Fenster nutzen.

## Build und Release

- `installer/build.ps1`: lädt die gepinnte Python-Distribution (Hash geprüft), installiert Abhängigkeiten und Paket, ruft Inno Setup (`iscc`) auf. Läuft lokal (für Wolfgangs Test) und in CI gleich.
- `installer/web-vault.iss`: Inno-Setup-Skript; Version aus `pyproject.toml`.
- `.github/workflows/release.yml`: auf `windows-latest`, bei Tag `v*`: Tests, Build, Rauchtest des installierten Pakets (stille Installation in ein Temp-Verzeichnis, `python.exe -m web_vault serve` + `scripts/smoke_stdio.py`, `import tkinter`), dann Release mit Setup-Datei und SHA256-Prüfsumme.

## Tests

- i18n: beide Sprachen haben dieselben Schlüssel; Sprachwahl nach Systemsprache.
- Unit-Tests für die Formularlogik (Vorlagen, aktive Felder, Validierung, „Token leer = unverändert“, Name nicht änderbar, doppelter Name).
- `purge` mit dem Test-Schlüsselbund.
- GUI: ein Rauchtest, der das Fenster mit Test-Speicher erzeugt und wieder schließt (in CI auf Windows möglich).
- Installer: der Rauchtest in der Release-Pipeline (oben).
- Manuell durch Wolfgang vor der Veröffentlichung: Setup auf einem Rechner ohne Python, Seite anlegen, in Claude Code lesen, Deinstallation mit und ohne Löschen.

## Dem Builder überlassen

- Genaues Layout, Abstände, Fenstergröße; Darstellung mit ttk-Standardthema.
- Wahl des Lock-Werkzeugs (`uv pip compile` o. ä.).
- Inno-Setup-Details (Icons, Texte der Setup-Seiten).

## Sprache und Lizenz

Von Wolfgang entschieden:
- **Deutsch und Englisch.** Die Sprache folgt der Windows-Anzeigesprache: Deutsch, wenn sie Deutsch ist, sonst Englisch.
- **Lizenz MIT** (`LICENSE` im Repo und im Setup).

Umsetzung (Entscheidung von Claude):
- Fenster: alle Texte über eine kleine Übersetzungstabelle (`src/web_vault/i18n.py`, zwei Wörterbücher de/en, kein gettext). Die Validierungsfehler aus `Site` (heute englisch) und die Token-Prüfung bekommen stabile Fehlercodes, die Fenster und CLI übersetzen. Ein Test prüft, dass beide Sprachen dieselben Schlüssel haben.
- CLI: nutzt dieselbe Tabelle und spricht damit ebenfalls beide Sprachen (heute nur Deutsch). Argparse-Hilfetexte dürfen englisch bleiben.
- Setup: Inno Setup mit den Sprachen Deutsch und Englisch, Auswahl automatisch nach Systemsprache.
- README: `README.md` auf Englisch, `README.de.md` auf Deutsch, gegenseitig verlinkt. Wolfgang-spezifische Formulierungen werden neutral („deine eigenen Schritte“).
