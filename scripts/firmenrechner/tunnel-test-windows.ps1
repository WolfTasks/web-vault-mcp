<#
  web-vault, Firmenrechner-Test 2, Windows-Teil.
  Anleitung: docs/firmenrechner-tunnel-test.md

  Startet einen Testserver auf 127.0.0.1:<Port> und baut einen Reverse-SSH-Tunnel zur
  WSL-Distribution auf. Danach in WSL tunnel-test-wsl.sh ausfuehren.
  Strg+C hier beendet Tunnel und Testserver und raeumt auf.

  Aufruf (ohne Adminrechte):
    powershell -ExecutionPolicy Bypass -File .\tunnel-test-windows.ps1 [-Port 8765] [-Distro <Name>]

  Die Datei ist absichtlich nur ASCII, damit Windows PowerShell 5.1 sie richtig liest.
#>
param(
    [int]$Port = 8765,
    [string]$Distro = ""
)

function Write-Step([string]$Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }
function Write-Result([string]$Name, [string]$Value) { Write-Host ("{0,-34} {1}" -f ($Name + ":"), $Value) }

$wslArgs = @()
if ($Distro) { $wslArgs = @("-d", $Distro) }

# --- 0b: SSH-Client und Schluessel ------------------------------------------------------------
Write-Step "0b SSH-Client unter Windows"
if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
    Write-Host "ssh.exe nicht gefunden. Der OpenSSH-Client fehlt, Test hier zu Ende." -ForegroundColor Red
    exit 1
}
$sshVersion = (cmd /c "ssh -V 2>&1" | Out-String).Trim()
$hasKey = (Test-Path "$env:USERPROFILE\.ssh\id_ed25519.pub") -or (Test-Path "$env:USERPROFILE\.ssh\id_rsa.pub")
Write-Result "ssh -V" $sshVersion
Write-Result "Schluessel vorhanden" $(if ($hasKey) { "ja" } else { "nein (ssh fragt nach dem WSL-Passwort)" })

# --- WSL-IP und -Benutzer ---------------------------------------------------------------------
Write-Step "WSL-Distribution"
$wslIp = ((& wsl @wslArgs hostname -I) | Out-String).Trim().Split(" ")[0]
$wslUser = ((& wsl @wslArgs whoami) | Out-String).Trim()
if (-not $wslIp -or -not $wslUser) {
    Write-Host "WSL antwortet nicht (wsl hostname -I / whoami). Laeuft die Distribution?" -ForegroundColor Red
    exit 1
}
Write-Result "WSL-IP" $wslIp
Write-Result "WSL-Benutzer = Windows-Benutzer" $(if ($wslUser -eq $env:USERNAME) { "ja" } else { "nein" })

# --- 1: Testserver ----------------------------------------------------------------------------
Write-Step "1 Testserver auf 127.0.0.1:$Port"
if (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port $Port ist unter Windows schon belegt. Bitte mit -Port <andere Zahl> neu starten." -ForegroundColor Red
    exit 1
}
$python = Join-Path $env:LOCALAPPDATA "Programs\web-vault-mcp\python\python.exe"
$pyPrefix = @()
if (-not (Test-Path $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $python = "py"; $pyPrefix = @("-3") }
    else { Write-Host "Kein Python gefunden (weder web-vault noch py). Siehe Anhang B der ersten Anleitung." -ForegroundColor Red; exit 1 }
}
Write-Result "Python" $python

$probe = Join-Path $env:TEMP "wv-probe"
New-Item -ItemType Directory -Force $probe | Out-Null
Set-Content -Path (Join-Path $probe "ok.txt") -Value "web-vault-probe-ok" -Encoding ascii

$server = $null
try {
    $serverArgs = $pyPrefix + @("-m", "http.server", "$Port", "--bind", "127.0.0.1", "--directory", "`"$probe`"")
    $server = Start-Process -FilePath $python -ArgumentList $serverArgs -PassThru -WindowStyle Hidden

    $local = "Fehler"
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 250
        try { $local = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$Port/ok.txt").Content.Trim(); break } catch { }
    }
    Write-Result "1 Gegentest unter Windows" $local
    if ($local -ne "web-vault-probe-ok") { Write-Host "Testserver antwortet nicht, Abbruch." -ForegroundColor Red; exit 1 }

    # --- 2: Tunnel ----------------------------------------------------------------------------
    Write-Step "2 Tunnel zu $wslUser@$wslIp"
    Write-Host "Beim ersten Mal fragt ssh evtl. nach dem WSL-Passwort."
    Write-Host "Laeuft der Tunnel, passiert hier nichts mehr. Das ist richtig." -ForegroundColor Yellow
    Write-Host "Jetzt in der WSL-Distribution ausfuehren:  bash tunnel-test-wsl.sh [<Container>]" -ForegroundColor Yellow
    Write-Host "Wenn das WSL-Skript dazu auffordert: hier Strg+C druecken." -ForegroundColor Yellow
    & ssh -N -R "${Port}:127.0.0.1:${Port}" `
        -o ExitOnForwardFailure=yes -o ServerAliveInterval=10 -o ServerAliveCountMax=3 `
        -o StrictHostKeyChecking=accept-new "$wslUser@$wslIp"
    Write-Result "2 ssh beendet, Exit-Code" "$LASTEXITCODE (Meldung oben bitte notieren)"
}
finally {
    if ($server) { Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue }
    Remove-Item -Recurse -Force $probe -ErrorAction SilentlyContinue
    Write-Host "Aufgeraeumt: Testserver beendet, $probe geloescht."
}
