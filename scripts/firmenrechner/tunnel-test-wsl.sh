#!/usr/bin/env bash
# web-vault, Firmenrechner-Test 2, WSL-Teil.
# Anleitung: docs/firmenrechner-tunnel-test.md
#
# Vorher unter Windows tunnel-test-windows.ps1 starten (Testserver + Tunnel).
# Aufruf in der WSL-Distribution (NICHT im Container):
#   bash tunnel-test-wsl.sh [<Container>]          Port ändern: PORT=8766 bash tunnel-test-wsl.sh
#
# Legt kurz das Incus-Proxy-Gerät "wvprobe" an und entfernt es am Ende immer wieder.
set -u

PORT="${PORT:-8765}"
CT="${1:-}"
DEV=wvprobe
URL="http://127.0.0.1:${PORT}/ok.txt"
declare -A R

step()   { printf '\n== %s\n' "$1"; }
result() { R["$1"]="$2"; printf '%-34s %s\n' "$1:" "$2"; }

# Abruf im Container: curl, sonst bash /dev/tcp.
ct_get() { # $1 = Host, weitere Argumente gehen an incus exec (z. B. --user 1000)
  local host="$1"; shift
  incus exec "$CT" "$@" -- sh -c "
    if command -v curl >/dev/null 2>&1; then curl -s --max-time 5 http://$host:$PORT/ok.txt
    else bash -c 'exec 3<>/dev/tcp/$host/$PORT; printf \"GET /ok.txt HTTP/1.0\r\n\r\n\" >&3; tail -n1 <&3'
    fi" 2>/dev/null | tr -d '\r' | tail -n1
}
ok_or_fail() { [ "$1" = "web-vault-probe-ok" ] && echo "$1" || echo "Fehler${1:+ ($1)}"; }

# --- Container bestimmen ----------------------------------------------------------------------
if [ -z "$CT" ]; then
  mapfile -t cts < <(incus list status=running -c n -f csv 2>/dev/null)
  if [ "${#cts[@]}" -ne 1 ]; then
    echo "Bitte den Containernamen angeben: bash $0 <Container>"; incus list -c ns; exit 1
  fi
  CT="${cts[0]}"
fi
echo "Container: $CT   Port: $PORT"

# --- 0a: Bestandsaufnahme ---------------------------------------------------------------------
step "0a Bestandsaufnahme WSL"
sshd=$(systemctl is-active ssh 2>/dev/null || systemctl is-active sshd 2>/dev/null)
result "0a sshd in WSL" "${sshd:-kein sshd aktiv}"
ss -tln 2>/dev/null | grep -q ':64342 ' && result "0a Port 64342 in WSL belegt" "ja" || result "0a Port 64342 in WSL belegt" "nein"
echo "-- incus config device show $CT (intellij-mcp: listen / connect / bind notieren):"
incus config device show "$CT"
if incus config device list "$CT" 2>/dev/null | grep -qx "$DEV"; then
  echo "Gerät $DEV gibt es schon (Rest eines früheren Tests?). Erst entfernen: incus config device remove $CT $DEV"; exit 1
fi

# --- 3: WSL -> Windows ------------------------------------------------------------------------
step "3 WSL -> Windows durch den Tunnel"
if ! ss -tln 2>/dev/null | grep -q "127.0.0.1:${PORT} "; then
  echo "Warte bis zu 60 s auf den Tunnel (Windows-Skript gestartet und angemeldet?) ..."
  for _ in $(seq 60); do ss -tln 2>/dev/null | grep -q "127.0.0.1:${PORT} " && break; sleep 1; done
fi
result "3 WSL -> Windows" "$(ok_or_fail "$(curl -s --max-time 5 "$URL" | tr -d '\r')")"
if [ "${R[3 WSL -> Windows]}" != "web-vault-probe-ok" ]; then
  echo "Ohne funktionierenden Tunnel sind die weiteren Schritte sinnlos. Abbruch."; exit 1
fi

# --- 4: Container -> Windows ------------------------------------------------------------------
step "4 Container -> Windows (Proxy-Gerät $DEV)"
cleanup() { incus config device remove "$CT" "$DEV" >/dev/null 2>&1 && echo "Aufgeräumt: Gerät $DEV entfernt."; }
trap cleanup EXIT
if ! incus config device add "$CT" "$DEV" proxy \
     listen=tcp:127.0.0.1:"$PORT" connect=tcp:127.0.0.1:"$PORT" bind=instance >/dev/null; then
  result "4 Proxy-Gerät anlegen" "Fehler"; exit 1
fi
result "4 incus exec (root) 127.0.0.1" "$(ok_or_fail "$(ct_get 127.0.0.1)")"
result "4 incus exec (root) localhost"  "$(ok_or_fail "$(ct_get localhost)")"
ctuser=$(incus exec "$CT" -- getent passwd 1000 2>/dev/null | cut -d: -f1)
if [ -n "$ctuser" ]; then
  result "4 als Benutzer $ctuser 127.0.0.1" "$(ok_or_fail "$(ct_get 127.0.0.1 --user 1000)")"
fi

# --- 5: ohne Tunnel ---------------------------------------------------------------------------
step "5 Was passiert ohne Tunnel?"
read -r -p "Jetzt im Windows-Fenster Strg+C drücken, dann hier Enter: " _
sleep 1
code=$(incus exec "$CT" -- curl -s --max-time 5 -o /dev/null -w '%{http_code}' "$URL" 2>/dev/null)
result "5 ohne Tunnel (HTTP-Code)" "${code:-kein curl im Container}"

# --- Zusammenfassung --------------------------------------------------------------------------
step "Ergebnis zum Mitbringen (Windows-Ausgaben ergänzen, Namen ggf. kürzen)"
for k in "${!R[@]}"; do printf '%-34s %s\n' "$k:" "${R[$k]}"; done | sort
printf '%-34s %s\n' "Port benutzt:" "$PORT"
