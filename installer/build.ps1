<#
.SYNOPSIS
  Builds the bundled Python app (build\app) and, unless -SkipInstaller, the setup (dist\web-vault-setup-<version>.exe).

.DESCRIPTION
  Base: the official python.org component MSIs (core, exe, lib, tcltk), extracted with an
  administrative install (msiexec /a): nothing is registered on this machine. The NuGet package
  was checked first and has no tkinter. Every download is verified against a pinned SHA256.
  Runs the same locally and in CI (Windows PowerShell 5.1 or later).
#>
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$PythonVersion = "3.14.11"
$Msis = [ordered]@{
    "core.msi"  = "05ff209bceef630ad8c2d2228af96bc05f4890ba71fc0d2fa96572cd902410f5"
    "exe.msi"   = "847464d900e1419439970dfe0a70f4dcd70f8afca40ff9a6e6db8d4207a39a6a"
    "lib.msi"   = "e29ed8f7c3b090fc8f59b7858ccc2e489693e52c286daf26552534ad57d71e75"
    "tcltk.msi" = "43dfb016abb21ba6882098159152cf09d7a6cf5039126fc39384b262f71d6cfe"
}

$Root = Split-Path -Parent $PSScriptRoot
$Cache = Join-Path $Root "build\cache\python-$PythonVersion"
$App = Join-Path $Root "build\app"
$Py = Join-Path $App "python"
$Dist = Join-Path $Root "dist"

function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit code $LASTEXITCODE" }
}

$Version = (Select-String -Path (Join-Path $Root "pyproject.toml") -Pattern '^version = "(.+)"$').Matches[0].Groups[1].Value
Write-Host "web-vault $Version, Python $PythonVersion"

# 1. Download and verify the MSIs
New-Item -ItemType Directory -Force $Cache | Out-Null
foreach ($name in $Msis.Keys) {
    $file = Join-Path $Cache $name
    if (-not (Test-Path $file)) {
        Invoke-WebRequest -UseBasicParsing -Uri "https://www.python.org/ftp/python/$PythonVersion/amd64/$name" -OutFile $file
    }
    $hash = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLower()
    if ($hash -ne $Msis[$name]) {
        Remove-Item $file
        throw "SHA256 mismatch for $name (got $hash)"
    }
}

# 2. Extract into build\app\python (administrative install, no registration)
if (Test-Path $App) { Remove-Item -Recurse -Force $App }
New-Item -ItemType Directory -Force $Py | Out-Null
foreach ($name in $Msis.Keys) {
    $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList @("/a", "`"$(Join-Path $Cache $name)`"", "TARGETDIR=`"$Py`"", "/qn")
    if ($p.ExitCode -ne 0) { throw "msiexec /a $name failed with exit code $($p.ExitCode)" }
}
Get-ChildItem $Py -Filter *.msi | Remove-Item
$PyExe = Join-Path $Py "python.exe"

# 3. Dependencies from the hashed lock file, then our package (pure Python, copied as-is)
Invoke-Native $PyExe @("-m", "ensurepip", "--default-pip")
Invoke-Native $PyExe @("-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
    "--require-hashes", "--only-binary=:all:", "-r", (Join-Path $Root "installer\requirements.txt"))
$SitePackages = Join-Path $Py "Lib\site-packages"
Copy-Item -Recurse (Join-Path $Root "src\web_vault") $SitePackages
Get-ChildItem -Recurse -Directory -Filter __pycache__ (Join-Path $SitePackages "web_vault") | Remove-Item -Recurse -Force
Invoke-Native $PyExe @("-m", "pip", "uninstall", "--disable-pip-version-check", "-y", "pip")
$Scripts = Join-Path $Py "Scripts"
if (Test-Path $Scripts) { Remove-Item -Recurse -Force $Scripts }

# 4. Isolated mode: no user site-packages, no PYTHONPATH/PYTHONHOME from the environment
Set-Content -Encoding Ascii -Path (Join-Path $Py "python314._pth") -Value @(".", "python314.zip", "DLLs", "Lib", "Lib\site-packages", "import site")
Invoke-Native $PyExe @("-m", "compileall", "-q", $SitePackages)
Invoke-Native $PyExe @("-c", "import tkinter, web_vault.gui, web_vault.server; print('bundle ok')")

foreach ($doc in @("LICENSE", "README.md", "README.de.md")) {
    $src = Join-Path $Root $doc
    if (Test-Path $src) { Copy-Item $src $App }
}

if ($SkipInstaller) { return }

# 5. Setup
$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found: winget install JRSoftware.InnoSetup" }
New-Item -ItemType Directory -Force $Dist | Out-Null
Invoke-Native $Iscc @("/Q", "/DAppVersion=$Version", "/O$Dist", (Join-Path $Root "installer\web-vault.iss"))
Write-Host "Setup: $(Join-Path $Dist "web-vault-setup-$Version.exe")"
