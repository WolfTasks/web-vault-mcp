# Zugriff aus einem Incus-Container: Stand der Überlegungen

Status: **Brainstorming, nicht freigegeben.** Es wird noch nichts gebaut. Als Nächstes kommen die
Ergebnisse vom Firmenrechner (siehe `docs/firmenrechner-test.md`). Danach folgen die Wahl des
Ansatzes und ein Design-Dokument zur Freigabe.

## Ausgangslage

- Auf dem Firmenrechner läuft Claude Code nur in einem Incus-Container, der über WSL gestartet wird.
- web-vault darf auf Windows unter dem eigenen Benutzer installiert werden, ohne Adminrechte.
- Die heutige Anbindung (stdio, Claude startet `python.exe -m web_vault serve` selbst) funktioniert
  aus dem Container nicht, weil Claude dort kein Windows-Programm starten kann.
- Die Einträge in `%USERPROFILE%\.claude\settings.json` (Allow und Deny für web-vault) gelten nur für
  ein Claude Code, das direkt unter Windows läuft. Für das `~/.claude` im Container gelten sie nicht.

## Anforderung des Nutzers

- Die Container-Variante ist **nur für Firmenrechner** gedacht.
- Die bisherige Variante (stdio, Claude Code direkt unter Windows) muss **unverändert
  weiter funktionieren**. Das bleibt der Standard. Die HTTP-Anbindung ist ein zusätzlicher,
  optionaler Betriebsmodus.

## Vorgeschlagene Architektur (noch nicht bestätigt)

```
Container (Claude Code)              WSL-Distribution              Windows (eigener Benutzer)
http://127.0.0.1:8765/mcp  ──Incus-Proxy──▶  127.0.0.1:8765  ──WSL "mirrored"──▶  web-vault, nur an 127.0.0.1
                                                                                  Token im Anmeldeinformationsspeicher,
                                                                                  Schreib-Bestätigung als Windows-Dialog
```

- web-vault läuft auf Windows als streamable-HTTP-MCP-Server und hört nur auf `127.0.0.1`. Dafür
  braucht es keine Firewall-Freigabe und keine Adminrechte.
- Ein Verbindungsschlüssel (Bearer) sorgt dafür, dass nicht jedes lokale Programm den Server nutzen
  kann. Er ist etwas anderes als die Website-Tokens.
- Im WSL-Modus `mirrored` erreicht die WSL-Distribution Windows' `127.0.0.1` direkt.
- Ein Incus-Proxy-Gerät (`bind=instance`) macht den Port im Container auf `127.0.0.1` verfügbar.
- Claude Code im Container verbindet sich mit `claude mcp add --transport http ...`.
- Sicherheitsgewinn: Aus dem Container ist der Windows-Anmeldeinformationsspeicher nicht lesbar.
  Die "Hürde" wird damit zu einer echten Sperre.
- Die Schreib-Bestätigung bleibt ein Windows-Dialog, den Claude nicht selbst bestätigen kann.

## Offene Fragen (vom Firmenrechner zu klären)

1. Welchen WSL-Netzwerkmodus gibt `wslinfo --networking-mode` aus? Bei `nat` ist zu klären, ob die
   Umstellung in `.wslconfig` erlaubt ist und funktioniert.
2. Darf der Benutzer ohne `sudo` Incus-Geräte hinzufügen (`incus config device add`)?
3. Kommt man wirklich durch, also Windows 127.0.0.1 → WSL → Container? Geprüft wird das mit einem
   einfachen Testserver.
4. Welche Claude-Code-Version läuft im Container? Wichtig für `--transport http` und `--header`.

## Noch offen für das Design (nach den Ergebnissen)

- Wie startet der HTTP-Server unter Windows: Autostart beim Anmelden oder Start von Hand aus dem
  Startmenü?
- Wo liegt der Verbindungsschlüssel, und wie kommt er in den Container, ohne in Claudes Kontext zu
  landen?
- Port fest oder einstellbar, und Verhalten bei belegtem Port.
- Ob der Installer eine Option "Für Container/WSL bereitstellen" bekommt.
- Ausweichwege, falls `mirrored` oder das Proxy-Gerät gesperrt ist. Beides ist umständlicher.
