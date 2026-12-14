# Zugriff aus einem Incus-Container: Stand der Überlegungen

Status: **Brainstorming, nicht freigegeben.** Es wird noch nichts gebaut. Test 1
(`docs/firmenrechner-test.md`) ist erledigt. Als Nächstes kommt Test 2
(`docs/firmenrechner-tunnel-test.md`). Danach folgt ein Design-Dokument zur Freigabe.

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

## Ergebnis Test 1 (2026-12-14)

- WSL-Netzwerkmodus ist **`nat`**. Die WSL-Distribution erreicht Windows' `127.0.0.1` nicht
  ("Connection refused"). Der Weg über `mirrored` ist damit nicht der Standard. Ob die Umstellung
  erlaubt wäre, ist offen, und sie wiche vom Firmen-Setup ab.
- Der Benutzer ist in `incus-admin` und darf Incus-Geräte ohne `sudo` anlegen.
- Claude Code im Container: 2.1.346.
- Das Firmen-Setup bindet IntelliJ-MCP (Windows) schon über einen **Reverse-SSH-Tunnel**
  (Windows-OpenSSH → sshd in WSL, `ssh -N -R port:127.0.0.1:port`) und ein Incus-Proxy-Gerät an.
  Dabei kommt `127.0.0.1` als Host an. Mit der WSL-Adapter-IP antwortet der Server mit 403.
- Neuer Favorit deshalb: derselbe Tunnel-Weg für web-vault (siehe unten). Verworfen:
  Bindung an die vEthernet-IP (öffnet den Server ins WSL-Netz, Firewall) und web-vault in WSL
  (der Windows-Anmeldeinformationsspeicher fehlt dort).

## Vorgeschlagene Architektur (Stand vor Test 1, Netzweg überholt)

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

## Neuer Favorit: Reverse-SSH-Tunnel (Test 2 steht aus)

```
Container http://127.0.0.1:8765/mcp ──Incus-Proxy──▶ WSL 127.0.0.1:8765 ◀──ssh -R── Windows web-vault, nur 127.0.0.1
```

Folgerungen für das Design:

- **Bearer-Schlüssel ist Pflicht.** Über Tunnel und Proxy erreicht jeder Prozess im Container den
  Port, unter Windows jeder lokale Prozess.
- **Host- und Origin-Prüfung** muss `127.0.0.1` und `localhost` akzeptieren. Durch den Tunnel
  kommt `127.0.0.1` an.
- **Fester, einstellbarer Port** (Standard z. B. 8765). Wechselnde Ports brechen Tunnel und
  Proxy-Gerät.
- **Health-Endpoint** (z. B. `/ok`, ohne Schlüssel, ohne Daten). Er hilft, `000` (Tunnel weg),
  401 (Schlüssel falsch) und 403 (Host-Header) auseinanderzuhalten.
- **Tunnel-Hilfe:** ein Doku-Snippet für das vorhandene Tunnel-Skript (zusätzliches `-R`) oder ein
  eigenes Skript mit Reconnect-Schleife. Später eventuell eine Option "Tunnel beim Start von
  web-vault öffnen".
- **Proxy-Gerät:** `incus config device add <CT> web-vault proxy listen=tcp:127.0.0.1:<port>
  connect=tcp:127.0.0.1:<port> bind=instance`. Gehört in die Doku, eventuell als Skript für WSL.

## Noch offen für das Design (nach den Ergebnissen)

- Wie startet der HTTP-Server unter Windows: Autostart beim Anmelden oder Start von Hand aus dem
  Startmenü?
- Wo liegt der Verbindungsschlüssel, und wie kommt er in den Container, ohne in Claudes Kontext zu
  landen?
- Port fest oder einstellbar, und Verhalten bei belegtem Port.
- Ob der Installer eine Option "Für Container/WSL bereitstellen" bekommt.
- Ausweichweg `mirrored`, falls der Tunnel nicht geht (Richtlinie, VPN, Docker/Incus-Netz unklar).
- Wer startet den Tunnel, wenn IntelliJ nicht läuft (heute ein IntelliJ-Startup-Task)?
- Automatisierung: Windows erreicht WSL über `wsl.exe` direkt (ohne SSH). web-vault könnte so die
  Einrichtung selbst erledigen: WSL-IP und -Benutzer ermitteln, den eigenen Public Key in
  `~/.ssh/authorized_keys` eintragen, das Incus-Proxy-Gerät anlegen und
  `claude mcp add --transport http ...` im Container ausführen (`wsl incus exec ...`). Der Tunnel
  selbst wäre ein Hintergrundprozess von web-vault mit Reconnect. Nicht automatisierbar ist nur das
  Einrichten von sshd in WSL, denn das braucht `sudo`.
