# Test auf dem Firmenrechner, Teil 2: Reverse-SSH-Tunnel Windows → WSL → Container

Der erste Test (`firmenrechner-test.md`) hat gezeigt: WSL läuft im Modus **`nat`**. Die
WSL-Distribution erreicht deshalb Windows' `127.0.0.1` nicht ("Connection refused").

Dieser Test prüft den Weg, den die interne Incus-Anleitung schon für IntelliJ-MCP vorsieht: Ein
**Reverse-SSH-Tunnel**, den Windows zur WSL-Distribution aufbaut, und dahinter ein
**Incus-Proxy-Gerät** in den Container.

```
Windows 127.0.0.1:8765 ──ssh -R──▶ WSL 127.0.0.1:8765 ──Incus-Proxy──▶ Container 127.0.0.1:8765
```

Wie beim ersten Test gilt:

- web-vault selbst wird noch nicht benutzt. Es braucht keine Tokens und kein Passwort für Websites.
- Es werden keine Adminrechte gebraucht, und es wird nichts dauerhaft verändert.
- Ein vorhandener IntelliJ-Tunnel wird **nicht** angefasst. Dieser Test baut einen eigenen,
  zweiten Tunnel nur für Port 8765.

Dauer: etwa 15 Minuten. `<CT>` steht für den Namen deines Containers (`incus list`).

## Schneller Weg: zwei Skripte

Die Schritte 0 bis 5 samt Aufräumen sind in `scripts/firmenrechner/` automatisiert. Bitte lies
beide Skripte vorher kurz durch.

1. **Windows-PowerShell** (Fenster offen lassen):
   `powershell -ExecutionPolicy Bypass -File .\tunnel-test-windows.ps1`
   Das Skript prüft ssh und WSL, startet den Testserver und baut den Tunnel auf.
2. **WSL-Distribution**, nicht im Container: `bash tunnel-test-wsl.sh [<CT>]`
   Das Skript prüft sshd, testet den Weg WSL → Windows, legt `wvprobe` an und testet im Container.
   Es fordert dich auf, den Tunnel unter Windows mit Strg+C zu beenden (Schritt 5), und entfernt
   `wvprobe` am Ende in jedem Fall.

Beide Skripte geben Zeilen im Format der Vorlage aus. Die Ausgaben beider Fenster zusammen sind
das Ergebnis. Anderer Port: `-Port 8766` unter Windows und `PORT=8766 bash ...` in WSL.
Bricht ein Skript ab oder willst du es lieber von Hand machen, gelten die Schritte unten.

> Bitte prüfe die Ausgaben vor dem Weitergeben. Sie können Rechner-, Benutzer- oder Firmennamen
> enthalten. Für die Auswertung zählen nur die Ergebnisse. **Nichts davon kommt ins Repo**, denn es
> ist öffentlich.

---

## Schritt 0: Bestandsaufnahme

### 0a: Ist SSH in WSL bereit? (in der WSL-Distribution, NICHT im Container)

```bash
whoami
hostname -I
systemctl is-active ssh 2>/dev/null || systemctl is-active sshd 2>/dev/null || echo "kein sshd aktiv"
ss -tlnp 2>/dev/null | grep -E ':22 |:64342 |:8765 ' || echo "keiner der Ports belegt"
ls -l ~/.ssh/authorized_keys 2>/dev/null || echo "keine authorized_keys"
incus config device show <CT>
```

Was das zeigt:

- `whoami`: Dein WSL-Benutzername. Er kann vom Windows-Namen abweichen. In Schritt 2 brauchst du
  den **WSL**-Namen.
- `hostname -I`: Die erste Adresse ist die WSL-IP. Sie ändert sich bei jedem WSL-Neustart.
- `systemctl`: Ist hier `active`, läuft der SSH-Server. Steht dort "kein sshd aktiv", **hier
  aufhören** und das notieren. Einrichten braucht `sudo` und gehört zur Incus-Anleitung, nicht zu
  diesem Test.
- `ss`: Lauscht `:64342`, läuft gerade ein IntelliJ-Tunnel. Lauscht schon etwas auf `:8765`,
  nimm in **allen** folgenden Befehlen eine andere Zahl, zum Beispiel `8766`.
- `incus config device show`: Zeigt die Einstellungen von `intellij-mcp`. Interessant sind
  `listen`, `connect` und `bind`.

### 0b: SSH-Client unter Windows (in Windows-PowerShell)

```powershell
ssh -V
Test-Path "$env:USERPROFILE\.ssh\id_ed25519.pub"
Test-Path "$env:USERPROFILE\.ssh\id_rsa.pub"
```

`ssh -V` muss eine OpenSSH-Version ausgeben. Steht bei einem der beiden `Test-Path` ein `True`,
gibt es schon einen Schlüssel. Fehlt er, fragt `ssh` in Schritt 2 nach dem WSL-Passwort. Für
diesen Test ist das in Ordnung.

## Schritt 1: Testserver unter Windows (Windows-PowerShell, Fenster 1)

Wie im ersten Test. Der Server liefert nur eine Textdatei aus und hört nur auf `127.0.0.1`:

```powershell
$probe = Join-Path $env:TEMP "wv-probe"
New-Item -ItemType Directory -Force $probe | Out-Null
Set-Content -Path (Join-Path $probe "ok.txt") -Value "web-vault-probe-ok" -Encoding ascii
& "$env:LOCALAPPDATA\Programs\web-vault-mcp\python\python.exe" -m http.server 8765 --bind 127.0.0.1 --directory $probe
```

Ist web-vault nicht installiert, geht auch ein anderes Python:
`py -3 -m http.server 8765 --bind 127.0.0.1 --directory $probe`. Fenster offen lassen.

Kurzer Gegentest in einem **zweiten** PowerShell-Fenster:

```powershell
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/ok.txt).Content
```

Erwartet: `web-vault-probe-ok`.

## Schritt 2: Tunnel aufbauen (Windows-PowerShell, Fenster 2)

```powershell
$wslIp   = (wsl hostname -I).Trim().Split(" ")[0]
$wslUser = (wsl whoami).Trim()
ssh -N -R "8765:127.0.0.1:8765" -o ExitOnForwardFailure=yes -o ServerAliveInterval=10 -o ServerAliveCountMax=3 "$wslUser@$wslIp"
```

- Beim ersten Mal fragt `ssh`, ob du dem Host-Schlüssel vertraust: `yes`.
- Fragt es nach einem Passwort, ist das dein **WSL**-Passwort.
- Danach passiert scheinbar nichts. Das ist richtig: `-N` hält nur den Tunnel offen. Fenster
  offen lassen.

Mögliche Fehler (bitte wörtlich notieren):

| Meldung | Bedeutung |
|---|---|
| `Connection refused` | In WSL läuft kein sshd (siehe Schritt 0a) |
| `Connection timed out` | Windows erreicht die WSL-IP nicht. Firewall oder VPN? |
| `remote port forwarding failed for listen port 8765` | Port 8765 ist in WSL schon belegt. Andere Zahl nehmen. |
| `Permission denied (publickey)` | sshd erlaubt nur Schlüssel, und deiner steht nicht in `authorized_keys` |

## Schritt 3: WSL → Windows durch den Tunnel (in der WSL-Distribution)

```bash
curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
```

Erwartet: `web-vault-probe-ok`. Das ist der Schritt, der im ersten Test fehlgeschlagen ist.

## Schritt 4: Container → Windows (in der WSL-Distribution)

```bash
incus config device add <CT> wvprobe proxy listen=tcp:127.0.0.1:8765 connect=tcp:127.0.0.1:8765 bind=instance
incus exec <CT> -- curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
```

Erwartet: `web-vault-probe-ok`.

Danach im **normalen Container-Terminal**, also als der Benutzer, unter dem Claude läuft:

```bash
curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
curl -s --max-time 5 http://localhost:8765/ok.txt || echo "Fehler mit localhost"
```

Die zweite Zeile zeigt, ob `localhost` im Container genauso funktioniert wie `127.0.0.1`. Kann sein,
dass sie fehlschlägt, weil `localhost` zuerst `::1` (IPv6) probiert. Bitte einfach notieren.

## Schritt 5: Was passiert, wenn der Tunnel weg ist?

Im **PowerShell-Fenster 2** den Tunnel mit **Strg+C** beenden. Dann im Container-Terminal:

```bash
curl -s --max-time 5 -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8765/ok.txt
```

Wahrscheinlich steht dort `000`. Genau das sieht man später, wenn der Tunnel nicht läuft. Notiere,
was dort steht.

## Aufräumen (wichtig)

In der **WSL-Distribution**:

```bash
incus config device remove <CT> wvprobe
```

Unter Windows den Testserver in Fenster 1 mit **Strg+C** beenden, falls noch nicht geschehen auch
den Tunnel in Fenster 2. Den Ordner `%TEMP%\wv-probe` kannst du löschen.

---

## Vorlage für die Ergebnisse

```text
web-vault-Setup 0.2.0 ließ sich installieren:  ja / nein (Meldung: ...) / nicht probiert
0a sshd in WSL:                         active / kein sshd aktiv
0a WSL-Benutzer = Windows-Benutzer:     ja / nein
0a Port 64342 in WSL belegt:            ja / nein
0a intellij-mcp (listen / connect / bind): ...
0b ssh -V:                              (Version) / fehlt
0b Schlüssel vorhanden:                 ja / nein
1  Gegentest unter Windows:             web-vault-probe-ok / Fehler
2  ssh-Tunnel:                          läuft / Fehler (Meldung: ...)
2  Anmeldung per:                       Schlüssel / Passwort
3  WSL -> Windows:                      web-vault-probe-ok / Fehler
4  incus exec:                          web-vault-probe-ok / Fehler
4  Container-Terminal 127.0.0.1:        web-vault-probe-ok / Fehler
4  Container-Terminal localhost:        web-vault-probe-ok / Fehler
5  ohne Tunnel:                         (HTTP-Code)
Port benutzt:                           8765 / anderer: ...
Proxy-Gerät wieder entfernt:            ja
Sonstiges / Auffälligkeiten:
```
