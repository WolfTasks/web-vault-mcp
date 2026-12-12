# Test auf dem Firmenrechner: Kommt der Container an Windows heran?

Diese Anleitung prüft, ob Claude Code im Incus-Container später einen web-vault-Server erreichen
kann, der unter Windows läuft. Dafür wird **noch nichts von web-vault selbst** benutzt:

- Es werden keine Tokens gebraucht und kein Passwort eingegeben.
- Es wird nichts dauerhaft verändert. Das Test-Gerät im Container wird am Ende wieder entfernt.
- Es werden keine Adminrechte gebraucht.

Dauer: etwa 10 Minuten. Die Ergebnisse trägst du am Ende in die Vorlage ein und bringst sie mit.

> Bitte prüfe die Ausgaben vor dem Weitergeben. Sie können Container-, Rechner- oder Benutzernamen
> deiner Firma enthalten. Kürze sie ruhig, für die Auswertung zählen nur die Ergebnisse.

In den Befehlen steht `<CT>` für den Namen deines Containers. Du siehst ihn in Schritt 1 bei
`incus list`.

---

## Schritt 1: Bestandsaufnahme (in der WSL-Distribution, NICHT im Container)

Öffne die WSL-Distribution, aus der du den Container startest, und führe aus:

```bash
wslinfo --networking-mode 2>/dev/null || echo "wslinfo nicht vorhanden"
incus list
incus config device list <CT>
id
```

Was das zeigt:

- `wslinfo`: Der WSL-Netzwerkmodus. **`mirrored`** ist der einfache Weg. Bei **`nat`** geht es mit
  Schritt 2 trotzdem weiter. Gibt Schritt 2 dann "Fehler" aus, ist das erwartet, siehe Anhang A.
- `incus config device list`: Funktioniert der Befehl ohne `sudo`, kannst du selbst Geräte
  hinzufügen. Endet er mit "permission denied", notiere das. Mit `sudo incus ...` geht es
  vielleicht trotzdem, ist aber eine eigene Information.
- `id`: Zeigt, ob du in der Gruppe `incus` oder `incus-admin` bist.

Zusätzlich in **Windows-PowerShell**:

```powershell
wsl --version
```

## Schritt 2: Windows → WSL (Testserver auf Windows)

Dafür brauchst du ein Python unter Windows. Am einfachsten installierst du web-vault 0.2.0 aus dem
Release, denn das ist später ohnehin nötig:

- Datei: `web-vault-setup-0.2.0.exe` aus dem Release v0.2.0.
  **Das Repo ist privat.** Der Link https://github.com/WolfTasks/web-vault-mcp/releases/tag/v0.2.0
  funktioniert nur, wenn du im Browser mit deinem GitHub-Konto angemeldet bist. Ohne Anmeldung
  zeigt er "404". Bring die Datei sonst auf einem anderen Weg mit, zum Beispiel per USB-Stick oder
  aus deinem eigenen Cloud-Speicher, falls die Firma das erlaubt.
- Prüfsumme (SHA256), damit du sicher bist, dass die Datei unverändert ist:
  `a8d6423f37d726bf0866b06337a73113fb6cf39d339e6b87c4b6c5822bd9ab57`.
  Prüfen in PowerShell: `Get-FileHash .\web-vault-setup-0.2.0.exe -Algorithm SHA256`
- Die Installation läuft ohne Adminrechte. Die Option "In Claude Code eintragen" erscheint nur, wenn
  `claude` unter Windows gefunden wird. Ist sie da, lass sie aus, denn Claude läuft bei dir ja im
  Container.
- Smartscreen kann warnen, weil das Setup nicht signiert ist ("Weitere Informationen" →
  "Trotzdem ausführen"). Wird das Setup von der Firma blockiert, notiere das und mach mit Anhang B
  weiter.

Dann in **Windows-PowerShell** einen winzigen Testserver starten. Er liefert nur eine einzige
Textdatei aus und hört nur auf `127.0.0.1`:

```powershell
$probe = Join-Path $env:TEMP "wv-probe"
New-Item -ItemType Directory -Force $probe | Out-Null
Set-Content -Path (Join-Path $probe "ok.txt") -Value "web-vault-probe-ok" -Encoding ascii
& "$env:LOCALAPPDATA\Programs\web-vault-mcp\python\python.exe" -m http.server 8765 --bind 127.0.0.1 --directory $probe
```

Das Fenster offen lassen. Der Server läuft, bis du **Strg+C** drückst.

> Meldet Python, dass der Port belegt ist, nimm in **allen** folgenden Befehlen statt `8765` eine
> andere Zahl, zum Beispiel `8766`.

Jetzt in der **WSL-Distribution** (nicht im Container):

```bash
curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
```

Erwartet: `web-vault-probe-ok`. Wenn `curl` fehlt, geht auch:

```bash
python3 -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8765/ok.txt',timeout=5).read().decode())"
```

## Schritt 3: WSL → Container (Incus-Proxy-Gerät)

Der Testserver aus Schritt 2 läuft weiter. In der **WSL-Distribution**:

```bash
incus config device add <CT> wvprobe proxy listen=tcp:127.0.0.1:8765 connect=tcp:127.0.0.1:8765 bind=instance
incus exec <CT> -- curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
```

Erwartet: `web-vault-probe-ok`. Fehlt `curl` im Container, geht es auch über bash:

```bash
incus exec <CT> -- bash -c 'exec 3<>/dev/tcp/127.0.0.1/8765; printf "GET /ok.txt HTTP/1.0\r\n\r\n" >&3; cat <&3'
```

Hier sollte am Ende ebenfalls `web-vault-probe-ok` stehen.

Den Test auch einmal **im Container als der Benutzer, unter dem Claude läuft**, wiederholen, also
in deinem normalen Container-Terminal:

```bash
curl -s --max-time 5 http://127.0.0.1:8765/ok.txt || echo "Fehler"
```

### Aufräumen (wichtig)

```bash
incus config device remove <CT> wvprobe
```

Den Testserver unter Windows mit **Strg+C** beenden. Den Ordner `%TEMP%\wv-probe` kannst du löschen.

## Schritt 4: Claude-Code-Version im Container

Im Container:

```bash
claude --version
```

---

## Vorlage für die Ergebnisse

```text
WSL-Version (wsl --version, erste Zeile):
wslinfo --networking-mode:
incus config device list ohne sudo:      ok / permission denied / nur mit sudo
Gruppen aus `id` (nur incus*):
web-vault-Setup ließ sich installieren:  ja / nein (Meldung: ...)
Schritt 2  Windows -> WSL:              web-vault-probe-ok / Fehler (Meldung: ...)
Schritt 3  WSL -> Container (incus exec): web-vault-probe-ok / Fehler (Meldung: ...)
Schritt 3  Container-Terminal:          web-vault-probe-ok / Fehler
Port benutzt:                           8765 / anderer: ...
claude --version im Container:
Proxy-Gerät wieder entfernt:            ja
Sonstiges / Auffälligkeiten:
```

---

## Anhang A: Modus `nat` und Schritt 2 schlägt fehl

Dann kommt die WSL-Distribution nicht an Windows' `127.0.0.1`. Ob man auf `mirrored` umstellen darf,
ist zu klären. Die Umstellung braucht keine Adminrechte, kann aber von der Firma per Richtlinie
gesperrt sein oder VPN-Software beeinflussen.

**Nur ausprobieren, wenn das in Ordnung ist.** Außerdem stoppt `wsl --shutdown` alle laufenden
WSL-Distributionen und damit auch den Container, also vorher Arbeit sichern.

1. In `%USERPROFILE%\.wslconfig` eintragen (Datei anlegen, falls es sie nicht gibt; steht dort
   schon ein `[wsl2]`-Abschnitt, die Zeile darunter ergänzen):

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

2. In PowerShell `wsl --shutdown` ausführen, dann WSL neu starten.
3. `wslinfo --networking-mode` erneut prüfen. Steht dort weiter `nat`, ist die Einstellung
   wahrscheinlich per Richtlinie überschrieben.
4. Schritt 2 und 3 wiederholen.

Willst du das nicht ausprobieren, notiere einfach `nat`. Es gibt andere Wege, die aber umständlicher
sind.

## Anhang B: Setup wird blockiert

Dann notiere die genaue Meldung. Für Schritt 2 genügt notfalls jedes andere Python unter Windows,
falls eins vorhanden ist (`py -3 -m http.server 8765 --bind 127.0.0.1 --directory $probe`). Ob
web-vault auf dem Firmenrechner überhaupt laufen darf, ist dann aber eine eigene Frage.
