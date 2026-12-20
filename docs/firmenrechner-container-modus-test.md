# Test auf dem Firmenrechner, Teil 3: Container-Modus

Teil 2 (`firmenrechner-tunnel-test.md`) hat gezeigt, dass der Reverse-SSH-Tunnel Windows → WSL →
Container funktioniert. Dieser Test prüft den fertigen **Container-Modus** von web-vault:

```
Windows 127.0.0.1:8765 ──ssh -R──▶ WSL 127.0.0.1:8765 ──Incus-Proxy──▶ Container 127.0.0.1:8765
        (web-vault container run, Bearer-Schlüssel)                      (claude mcp, Header)
```

Rahmen:

- Es werden keine Adminrechte und kein `sudo` gebraucht. **Es muss keine `.ps1`-Datei ausgeführt
  werden** (PowerShell ist per Richtlinie eingeschränkt). Alles geht über das web-vault-Fenster, die
  Kommandozeile (`python.exe -m web_vault ...`) und `wsl.exe`.
- Der Schlüssel (Verbindungsschlüssel, Bearer-Token) darf **nirgends** ausgegeben und nicht in die
  Ergebnisse kopiert werden. Wo ein Befehl ihn ausgeben könnte, steht der Hinweis dabei.
- Der IntelliJ-Tunnel bleibt unberührt.
- Dauer: etwa 60 Minuten. `<DIST>` steht für den Namen der WSL-Distribution (`wsl -l -q`),
  `<CT>` für den Container (`incus list`).

> Bitte prüfe die Ausgaben vor dem Weitergeben. Für die Auswertung zählen nur die Ergebnisse in der
> Vorlage unten, ohne Firmen-, Rechner-, Benutzer- oder Containernamen und ohne IP-Adressen.
> **Nichts davon kommt ins Repo**, denn es ist öffentlich.

Abkürzung für Windows (Eingabeaufforderung oder PowerShell):

```bat
set WV="%LOCALAPPDATA%\Programs\web-vault-mcp\python\python.exe"
```

In PowerShell stattdessen `$WV = "$env:LOCALAPPDATA\Programs\web-vault-mcp\python\python.exe"` und
Aufrufe als `& $WV -m web_vault ...`.

---

## Schritt 0: Installation und Vorprüfung

1. Neues Setup installieren (nicht signiert: SmartScreen "Weitere Informationen → Trotzdem
   ausführen"). Klappt es nicht, Meldung notieren.
   Läuft Claude Code unter Windows, beendet das Setup dessen web-vault-Server (stdio); danach dort
   `/mcp` neu verbinden. Notieren, falls das Setup trotzdem meldet, es könne Anwendungen nicht schließen.
2. Im web-vault-Fenster ist der Knopf **"Container-Modus ..."** sichtbar.
3. In der WSL-Distribution (nicht im Container):

```bash
systemctl is-active ssh 2>/dev/null || systemctl is-active sshd 2>/dev/null || echo "kein sshd aktiv"
```

Steht dort "kein sshd aktiv", hier aufhören und notieren (sshd einrichten braucht `sudo`).

## Schritt 1: Werkzeuge ohne Login-Shell finden

Der Assistent ruft `incus` und `claude` über `wsl.exe --exec` ohne Login-Shell auf. Liegt `incus`
unter `/snap/bin`, steht das dort womöglich nicht im PATH. Prüfen (unter Windows):

```bat
wsl -d <DIST> --exec sh -c "command -v incus; command -v ssh"
wsl -d <DIST> --exec sh -c "incus list -c n -f csv"
```

Erwartet: Pfade für beide Befehle, dann die Containerliste. Notiere nur, ob `incus` gefunden wird
und ob der Pfad unter `/snap/bin` liegt. Fehlt `incus`, so schlägt der Assistent-Check "incus" fehl:
das ist ein Befund, kein Testabbruch.

Im Container (als der Benutzer, unter dem Claude läuft), `claude` über die Login-Shell, wie es der
Assistent tut:

```bash
incus exec <CT> -- su - <BENUTZER> -c 'command -v claude'
```

Und ohne Login-Shell zum Vergleich:

```bash
incus exec <CT> -- sh -c 'command -v claude || echo "nicht im PATH ohne Login-Shell"'
```

## Schritt 2: Einrichten von null

1. Fenster **"Container-Modus ..."** öffnen. Distribution, Container und Benutzer wählen, Port
   8765 lassen (ist er belegt, einen anderen eintragen und notieren).
2. Zuerst die **Prüfungen** laufen lassen. Notiere, welche Haken rot sind und welche Meldung dabei
   steht (ohne Namen).
3. **Einrichten** ausführen. Erwartet: alle Schritte grün, danach Status "verbunden" oder "wartet".

Kontrolle in der WSL-Distribution:

```bash
incus config device show <CT> | grep -c web-vault
grep -c ' web-vault$' ~/.ssh/authorized_keys
```

Erwartet: jeweils eine Fundstelle (Proxy-Gerät, `authorized_keys`-Zeile).

Kontrolle unter Windows (gibt keinen Schlüssel aus):

```bat
%WV% -m web_vault container status
reg query HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v web-vault-container
```

Zugriffsrechte der SSH-Schlüsseldatei (gibt keinen Schlüssel aus, nur die Berechtigten):

```bat
icacls "%LOCALAPPDATA%\web-vault-mcp\ssh\id_ed25519"
```

Erwartet: genau **ein** Eintrag, dein eigener Benutzer mit `(F)`, keine Zeilen mit `(I)` (geerbt),
kein `Administratoren`, `SYSTEM` oder `Benutzer`. Notiere nur die Zahl der Einträge und ob einer
geerbt ist. Stehen dort mehr Einträge, meldet der Dienst später womöglich "SSH-Schlüsseldatei ist für
andere lesbar".

## Schritt 3: Abschlusstest und Schlüssel im Container (`wsl.exe --exec`-Weg)

Der Verbindungsschlüssel wird über `wsl.exe --exec` und stdin in den MCP-Eintrag im Container
geschrieben. Es muss geprüft werden, dass er **wirklich ankommt** (nicht leer).

Im Container als der Claude-Benutzer (zeigt keinen Schlüssel):

```bash
claude mcp list 2>/dev/null | grep web-vault
```

Erwartet: `web-vault: http://127.0.0.1:8765/mcp (HTTP) - ✔ Connected`. Ein HTTP-Eintrag ist nur
"Connected", wenn der Schlüssel stimmt; ohne ihn antwortet der Server mit 401 (Befund: Übergabe über
`--exec` fehlgeschlagen). `claude mcp get` zeigt den Header in neueren Versionen nur als `[REDACTED]`
und taugt dafür nicht mehr. Zusätzlich der Praxistest:

1. `claude` im Container starten und `/mcp` öffnen: `web-vault` muss "connected" sein.
2. Ohne Bearer erreicht man den Server nicht. Diagnose in drei Stufen, im Container:

```bash
curl -s --max-time 5 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8765/ok
curl -s --max-time 5 -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8765/mcp
curl -s --max-time 5 -o /dev/null -w "%{http_code}\n" -H "Host: example.invalid" http://127.0.0.1:8765/ok
```

Erwartet: `200`, dann `401` (Schlüssel fehlt), dann `421` (falscher Host-Header). `000` heißt: Weg
zu (Tunnel oder Dienst läuft nicht).

## Schritt 4: Claude im Container nutzt web-vault

In `claude` im Container:

1. `list_sites` aufrufen lassen: die Seiten aus Windows erscheinen (Namen nicht notieren).
2. `web_read` auf eine harmlose Seite (GET).
3. `web_write` gegen ein harmloses Ziel (zum Beispiel Kommentar an einem Testticket): unter
   **Windows** muss die Bestätigung erscheinen (im Container-Modus immer der Windows-Dialog, nie eine
   Rückfrage im Chat). Einmal ablehnen (es wird nichts gesendet), einmal
   bestätigen.

## Schritt 5: Docker in WSL

Läuft in der WSL-Distribution Docker (Netz `docker0`), kann `hostname -I` eine falsche Adresse zuerst
liefern. Der Dienst nimmt die erste. In WSL:

```bash
first=$(hostname -I | awk '{print $1}'); ip -o -4 addr show | awk -v a="$first" '{split($4, p, "/")} p[1] == a {print "erste Adresse gehoert zu: " $2}'; unset first
```

Ausgegeben wird nur der Name der Schnittstelle, keine Adresse. Notiere nur, ob die **erste** Adresse
zu `eth0` oder zu `docker0` (oder einer anderen Schnittstelle) gehört, und ob der Dienst danach verbunden ist (`container status`, Fenster). Mit Docker laufend
und ohne: beides probieren, falls möglich.

## Schritt 6: WSL neu starten

1. `wsl --shutdown` (unter Windows), warten. Fenster/Status zeigt "wartet auf WSL". Der Dienst darf
   WSL **nicht** von selbst starten: prüfen mit `wsl -l -v` (Zustand `Stopped`).
2. WSL wieder starten (zum Beispiel `wsl -d <DIST> --exec true`), und die Container starten lassen,
   falls nötig. Die WSL-IP ist jetzt vermutlich eine andere.
3. Innerhalb weniger Minuten muss der Status wieder "verbunden" werden, **ohne Host-Key-Fehler** und
   ohne Eingriff. Im Container `curl ... /ok` liefert wieder `200`. Notiere die Dauer grob.

## Schritt 7: Parallel zum IntelliJ-Tunnel

IntelliJ-Tunnel (Port 64342) starten wie gewohnt. Dann prüfen: beide Tunnel laufen gleichzeitig,
IntelliJ-MCP funktioniert weiter, `/ok` im Container liefert weiter `200`. Danach einen Tunnel
beenden und prüfen, dass der andere unberührt bleibt.

## Schritt 8: Port in WSL schon belegt

Port 8765 in WSL künstlich belegen (zum Beispiel ein zweiter, vergessener Tunnel oder
`python3 -m http.server 8765 --bind 127.0.0.1` in WSL). Dienst neu starten
(`%WV% -m web_vault container stop`, dann Fenster/Autostart oder `container run`).
Erwartet: sichtbare Meldung "Port belegt" im Fenster bzw. in `container status`, **kein** schnelles
Endlos-Neustarten (Log `%LOCALAPPDATA%\web-vault-mcp\container.log` prüfen: wenige Zeilen, wachsende
Abstände). Belegung beenden, danach verbindet der Dienst von selbst.

## Schritt 9: Zweimal einrichten

Im Fenster **Einrichten** ein zweites Mal ausführen. Erwartet: alle Schritte grün, und weiterhin
**genau eine** Fundstelle für Proxy-Gerät und `authorized_keys`-Zeile (Befehle aus Schritt 2), ein
MCP-Eintrag (`claude mcp list` im Container zeigt `web-vault` einmal), und der Abschlusstest aus
Schritt 3 klappt unverändert.

## Schritt 10: web-vault aktualisieren, während der Dienst läuft

Der Dienst läuft und ist verbunden (`container status`). Das Setup **noch einmal** installieren
(gleiche oder neuere Version), das web-vault-Fenster vorher schließen.

Erwartet: keine Meldung über gesperrte Dateien, das Setup läuft durch. Der Installer beendet den
Dienst vorher und startet ihn danach wieder: kurz danach meldet `%WV% -m web_vault container status`
wieder "läuft" mit einer **neuen** PID, und `/ok` im Container liefert `200`. Notiere, ob eine
Meldung kam und ob der Dienst von selbst wieder lief.

## Schritt 11: Entfernen

1. **"Container-Modus entfernen"** im Fenster. Erwartet: alle Schritte grün.
2. Kontrolle in WSL und im Container:

```bash
incus config device show <CT> | grep -c web-vault
grep -c ' web-vault$' ~/.ssh/authorized_keys
incus exec <CT> -- su - <BENUTZER> -c 'claude mcp list' | grep -c web-vault
```

Erwartet: jeweils `0`. Unter Windows: `reg query ... /v web-vault-container` findet nichts mehr,
`container status` meldet "nicht eingerichtet" bzw. "läuft nicht". Der IntelliJ-Tunnel ist
unverändert. Der Rest (stdio-Eintrag von web-vault in Windows-Claude) funktioniert weiter.

## Schritt 12: Deinstallieren (optional, zuletzt)

Nur wenn web-vault danach nicht mehr gebraucht wird oder sofort neu installiert wird. Container-Modus
noch einmal einrichten (Schritt 2), dann web-vault über "Apps & Features" deinstallieren, **ohne**
vorher "Container-Modus entfernen".

Erwartet: Der Deinstaller zeigt den Hinweis, dass WSL und Container von Hand aufzuräumen sind, und
läuft ohne Fehler durch. Danach: `tasklist | findstr /i "pythonw ssh"` zeigt keinen web-vault-Dienst
und kein `ssh.exe` des Tunnels mehr, `reg query ... /v web-vault-container` findet nichts. Die
Aufräumschritte aus dem Hinweis in WSL ausführen und mit den Befehlen aus Schritt 11 prüfen (je `0`).

---

## Vorlage für die Ergebnisse

Ohne Firmen-, Rechner-, Benutzer- oder Containernamen und ohne IP-Adressen ausfüllen.

```text
web-vault-Setup ließ sich installieren:           ja / nein (Meldung: ...)
0  Knopf "Container-Modus ..." sichtbar:          ja / nein
0  sshd in WSL:                                   active / kein sshd aktiv
1  incus ohne Login-Shell gefunden:               ja / nein   (Pfad unter /snap/bin: ja / nein)
1  claude im Container, Login-Shell:              gefunden / nicht gefunden
1  claude im Container, ohne Login-Shell:         gefunden / nicht gefunden
2  Prüfungen im Assistenten:                      alle grün / rot: ... (Meldung ohne Namen)
2  Einrichten:                                    alle Schritte grün / Fehler bei: ...
2  Proxy-Gerät / authorized_keys je genau 1:      ja / nein
2  Autostart-Wert vorhanden:                      ja / nein
2  Schlüsseldatei: Einträge / geerbte:            ... / ja / nein
3  Bearer im MCP-Eintrag nicht leer:              ja (1) / nein (0) / nicht prüfbar, /mcp "connected": ja / nein
3  /ok, /mcp ohne Schlüssel, falscher Host:       (Codes, erwartet 200 / 401 / 421)
4  list_sites / web_read im Container:            ok / Fehler (Meldung: ...)
4  web_write: Bestätigung unter Windows:          erschien / nicht
5  Docker in WSL aktiv:                           ja / nein
5  Erste Adresse von hostname -I gehört zu:       eth0 / docker0 / andere
5  Tunnel verbunden:                              ja / nein
6  Nach WSL-Neustart wieder verbunden:            ja nach ca. ... min / nein
6  Host-Key-Fehler:                               nein / ja (Meldung: ...)
6  Dienst startete WSL von selbst:                nein / ja
7  Parallel zum IntelliJ-Tunnel:                  beide laufen / Konflikt (Meldung: ...)
8  Port in WSL belegt: Meldung sichtbar:          ja / nein
8  Endlos-Neustarten:                             nein / ja
9  Zweimal einrichten: je genau 1 Eintrag:        ja / nein
10 Update bei laufendem Dienst: Meldung:          keine / ja (Meldung: ...)
10 Dienst danach von selbst wieder da:            ja / nein
11 Entfernen: alles weg (je 0):                   ja / nein (übrig: ...)
12 Deinstallieren: Hinweis erschien, kein Rest:   ja / nein / nicht getestet
Sonstiges / Auffälligkeiten:
```
