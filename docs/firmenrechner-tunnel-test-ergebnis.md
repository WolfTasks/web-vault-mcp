# Firmenrechner-Test 2 (Reverse-SSH-Tunnel), Ergebnis vom 18.12.2026

Anonymisiert (keine Rechner-, Benutzer- oder Containernamen, keine IP).

```text
web-vault-Setup 0.2.0 ließ sich installieren:  ja (Python unter %LOCALAPPDATA%\Programs\web-vault-mcp vorhanden)
0a sshd in WSL:                         active
0a WSL-Benutzer = Windows-Benutzer:     ja
0a Port 64342 in WSL belegt:            nein (IntelliJ-Tunnel lief gerade nicht)
0a intellij-mcp (listen / connect / bind): tcp:127.0.0.1:64342 / tcp:127.0.0.1:64342 / instance
0b ssh -V:                              OpenSSH_for_Windows_9.5p2, LibreSSL 3.8.2
0b Schlüssel vorhanden:                 ja
1  Gegentest unter Windows:             web-vault-probe-ok
2  ssh-Tunnel:                          läuft
2  Anmeldung per:                       Passwort (Schlüssel vorhanden, aber nicht in authorized_keys der WSL)
3  WSL -> Windows:                      web-vault-probe-ok
4  incus exec:                          web-vault-probe-ok
4  Container-Terminal 127.0.0.1:        web-vault-probe-ok
4  Container-Terminal localhost:        web-vault-probe-ok (per incus exec als root getestet)
5  ohne Tunnel:                         000
Port benutzt:                           8765
Proxy-Gerät wieder entfernt:            ja
Sonstiges / Auffälligkeiten:
- Execution Policy per GPO (MachinePolicy = RemoteSigned); -ExecutionPolicy Bypass wirkt nicht.
  Skript trug Zone.Identifier; Start erst nach Unblock-File.
- Host-Key der WSL beim ersten Verbinden neu in known_hosts aufgenommen.
- Zeile "2 ssh beendet, Exit-Code" fehlt: Strg+C beendet das Skript vor dieser Ausgabe
  (der finally-Block räumt trotzdem auf).
```
