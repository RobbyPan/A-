#Requires -Version 5.1
<#
.SYNOPSIS
  One-shot setup for A-share valuation temperature (Windows).
.DESCRIPTION
  Checks Python / Node / Git, creates venv, installs deps, optional Electron deps,
  then starts the browser app. Safe to re-run.
#>
param(
  [switch]$SkipElectron,
  [switch]$NoStart,
  [switch]$Desktop
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg) { Write-Host "OK  $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "WARN $msg" -ForegroundColor Yellow }
function Fail($msg) { Write-Host "FAIL $msg" -ForegroundColor Red; exit 1 }

Write-Host @"

============================================
  A股宽基指数估值温度 · 安装脚本
  Repo root: $Root
============================================
"@

# --- Python ---
Write-Step "Checking Python 3.10+"
$py = $null
foreach ($cand in @("python", "py")) {
  try {
    if ($cand -eq "py") {
      $ver = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
      if ($LASTEXITCODE -eq 0 -and $ver) { $py = @("py", "-3"); break }
    } else {
      $ver = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
      if ($LASTEXITCODE -eq 0 -and $ver) { $py = @("python"); break }
    }
  } catch { }
}
if (-not $py) {
  Fail "Python 3 not found. Install from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
}
$verParts = $ver.Split(".")
if ([int]$verParts[0] -lt 3 -or ([int]$verParts[0] -eq 3 -and [int]$verParts[1] -lt 10)) {
  Fail "Need Python 3.10+, found $ver"
}
Write-Ok "Python $ver via $($py -join ' ')"

# --- venv ---
Write-Step "Creating / refreshing .venv"
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  & $py[0] ($py[1..($py.Length-1)] + @("-m", "venv", ".venv"))
  if (-not (Test-Path $venvPy)) { Fail "Failed to create .venv" }
}
Write-Ok ".venv ready"

Write-Step "Installing Python packages"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { Fail "pip install failed" }
Write-Ok "Python deps installed"

# --- dirs ---
New-Item -ItemType Directory -Force -Path (Join-Path $Root "data"), (Join-Path $Root "output") | Out-Null

# --- Node / Electron (optional) ---
$hasNode = $false
try {
  $nodeVer = & node -v 2>$null
  $npmVer = & npm -v 2>$null
  if ($nodeVer -and $npmVer) { $hasNode = $true }
} catch { }

if (-not $SkipElectron) {
  Write-Step "Electron desktop deps"
  if (-not $hasNode) {
    Write-Warn "Node.js not found. Browser mode still works. Install Node LTS if you need desktop/Electron."
  } else {
    Write-Ok "Node $nodeVer / npm $npmVer"
    Push-Location (Join-Path $Root "desktop")
    try {
      npm install
      if ($LASTEXITCODE -ne 0) { Fail "npm install failed in desktop/" }
      Write-Ok "Electron deps installed"
    } finally {
      Pop-Location
    }
  }
}

Write-Host "`nInstall complete." -ForegroundColor Green
Write-Host "Browser mode:  .\.venv\Scripts\python.exe app.py"
Write-Host "Or:            .\run.bat   (uses system python if on PATH)"
if ($hasNode -and -not $SkipElectron) {
  Write-Host "Desktop mode:  cd desktop; npm start"
}

if ($NoStart) { exit 0 }

if ($Desktop) {
  if (-not $hasNode) { Fail "Cannot start desktop mode without Node.js" }
  Write-Step "Starting Electron"
  Push-Location (Join-Path $Root "desktop")
  npm start
  Pop-Location
} else {
  Write-Step "Starting browser app (Ctrl+C to stop)"
  & $venvPy (Join-Path $Root "app.py")
}
