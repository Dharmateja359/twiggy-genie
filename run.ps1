<#
.SYNOPSIS
  One-command launcher for Twiggy Genie (Windows PowerShell 5.1 and PowerShell 7).

.DESCRIPTION
  Normal run : checks prerequisites + dataset, creates backend\.venv, installs dependencies, creates backend\.env
               (random local JWT secret only if absent), builds frontend\dist (npm ci + npm run build), then from backend:
               alembic upgrade head -> seed -> uvicorn on 127.0.0.1:8000. One process serves UI, /api, /mcp and the
               order simulator. Health is checked before the browser opens. Ctrl+C stops everything.
  -Test       : run pytest.            -Evaluate   : start the app, run evals.run_evals, stop the app.
  -Embeddings : install requirements-rag.txt and run scripts.generate_embeddings.

  Never changes execution policy, never installs global packages, never deletes a database, never publishes anything.
  If scripts are blocked, run once in THIS session only:  Set-ExecutionPolicy -Scope Process Bypass
#>
[CmdletBinding()]
param(
  [switch]$Test,
  [switch]$Evaluate,
  [switch]$Embeddings,
  [switch]$NoBrowser,
  [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$Root     = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend  = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$Dataset  = Join-Path $Root 'dataset'
$Venv     = Join-Path $Backend '.venv'
$VenvPy   = Join-Path $Venv 'Scripts\python.exe'
$EnvFile  = Join-Path $Backend '.env'
$Url      = "http://127.0.0.1:$Port"

function Write-Step([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Fail([string]$m)       { Write-Host "ERROR: $m" -ForegroundColor Red; exit 1 }

# Run a native command; PowerShell 5.1 turns native stderr into errors under 'Stop', so relax around the call.
function Invoke-Native([string]$File, [string[]]$Arguments, [string]$WorkDir) {
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  Push-Location $WorkDir
  try { & $File @Arguments; $code = $LASTEXITCODE } finally { Pop-Location; $ErrorActionPreference = $old }
  if ($code -ne 0) { Fail "'$File $($Arguments -join ' ')' failed with exit code $code" }
}

# ---------------------------------------------------------------- prerequisites
Write-Step 'Checking prerequisites'
$pyCmd = $null; $pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
  $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  & py -3.12 --version *> $null
  if ($LASTEXITCODE -eq 0) { $pyCmd = 'py'; $pyArgs = @('-3.12') }
  $ErrorActionPreference = $old
}
if (-not $pyCmd -and (Get-Command python -ErrorAction SilentlyContinue)) { $pyCmd = 'python' }
if (-not $pyCmd) { Fail 'Python 3.12+ not found. Install it from https://www.python.org/downloads/ (no global packages are installed by this script).' }
$pyVer = (& $pyCmd @pyArgs -c "import sys;print('%d.%d'%sys.version_info[:2])").Trim()
if ([version]$pyVer -lt [version]'3.12') { Fail "Python 3.12+ required (found $pyVer)." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Fail 'Node.js 22.12+ (or 24) not found. Install from https://nodejs.org/' }
$nodeVer = (node --version).Trim().TrimStart('v')
if ([version]($nodeVer.Split('-')[0]) -lt [version]'22.12.0') { Fail "Node 22.12+ required (found $nodeVer)." }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail 'npm not found.' }

foreach ($f in @('backend\requirements.txt','backend\alembic.ini','frontend\package.json','frontend\package-lock.json')) {
  if (-not (Test-Path (Join-Path $Root $f))) { Fail "Missing project file: $f" }
}
$needed = @('restaurants.json', 'intents.json')
$missing = @($needed | Where-Object { -not (Test-Path (Join-Path $Dataset $_)) })
if (-not (Test-Path (Join-Path $Dataset 'dishes.json')) -and -not (Test-Path (Join-Path $Dataset 'dishes(1).json'))) { $missing += 'dishes.json' }
if ($missing.Count -gt 0 -and -not $Test) {
  Write-Host "Dataset files missing in ${Dataset}: $($missing -join ', ')" -ForegroundColor Yellow
  Write-Host 'Copy the provided dataset (restaurants.json/csv, dishes.json/csv, intents.json, README.md) into the dataset\ folder, byte-for-byte, then re-run.' -ForegroundColor Yellow
  Write-Host 'Example:  Copy-Item "$HOME\Downloads\dataset\*" .\dataset\' -ForegroundColor Yellow
  Fail 'Input dataset not found - the catalogue is never invented. (Use -Test to run the offline test-suite without it.)'
}

# ---------------------------------------------------------------- virtualenv + dependencies
Write-Step 'Preparing backend\.venv'
if (-not (Test-Path $VenvPy)) { Invoke-Native $pyCmd ($pyArgs + @('-m', 'venv', $Venv)) $Backend }
Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements.txt') $Backend

# ---------------------------------------------------------------- .env (never overwritten; secret only if absent)
function New-Secret { $b = New-Object byte[] 48; (New-Object System.Security.Cryptography.RNGCryptoServiceProvider).GetBytes($b); [Convert]::ToBase64String($b).Replace('+','-').Replace('/','_').TrimEnd('=') }
if (-not (Test-Path $EnvFile)) {
  Write-Step 'Creating backend\.env from .env.example with a random local JWT secret'
  $text = Get-Content (Join-Path $Backend '.env.example') -Raw
  $text = [regex]::Replace($text, '(?m)^JWT_SECRET=.*$', "JWT_SECRET=$(New-Secret)")
  [System.IO.File]::WriteAllText($EnvFile, $text, (New-Object System.Text.UTF8Encoding($false)))
} else {
  $cur = Get-Content $EnvFile -Raw
  if ($cur -notmatch '(?m)^JWT_SECRET=\S{16,}') {
    Write-Step 'backend\.env has no JWT_SECRET: adding a random local one (other settings untouched)'
    if ($cur -match '(?m)^JWT_SECRET=') { $cur = [regex]::Replace($cur, '(?m)^JWT_SECRET=.*$', "JWT_SECRET=$(New-Secret)") }
    else { $cur = $cur.TrimEnd() + "`r`nJWT_SECRET=$(New-Secret)`r`n" }
    [System.IO.File]::WriteAllText($EnvFile, $cur, (New-Object System.Text.UTF8Encoding($false)))
  }
}

# ---------------------------------------------------------------- tests (offline)
if ($Test) {
  Write-Step 'Running pytest'
  Invoke-Native $VenvPy @('-m', 'pytest', '-q') $Backend
  exit 0
}

# ---------------------------------------------------------------- frontend
Write-Step 'Building frontend (npm ci + npm run build)'
Invoke-Native 'npm.cmd' @('ci', '--no-audit', '--no-fund') $Frontend
Invoke-Native 'npm.cmd' @('run', 'build') $Frontend

# ---------------------------------------------------------------- database
Write-Step 'Applying migrations'
Invoke-Native $VenvPy @('-m', 'alembic', 'upgrade', 'head') $Backend
Write-Step 'Seeding catalogue (idempotent)'
Invoke-Native $VenvPy @('-m', 'scripts.seed_database') $Backend

if ($Embeddings) {
  Write-Step 'Installing optional RAG dependencies and generating embeddings (downloads the local model on first use)'
  Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements-rag.txt') $Backend
  Invoke-Native $VenvPy @('-m', 'scripts.generate_embeddings') $Backend
  exit 0
}

function Wait-Health {
  for ($i = 0; $i -lt 60; $i++) {
    try { $r = Invoke-WebRequest -UseBasicParsing -Uri "$Url/api/health" -TimeoutSec 2; if ($r.StatusCode -eq 200) { return $true } } catch { Start-Sleep -Milliseconds 500 }
  }
  return $false
}

$uvArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port")

if ($Evaluate) {
  Write-Step 'Starting app for evaluation'
  $p = Start-Process -FilePath $VenvPy -ArgumentList $uvArgs -WorkingDirectory $Backend -PassThru -NoNewWindow
  try {
    if (-not (Wait-Health)) { Fail 'App did not become healthy.' }
    Invoke-Native $VenvPy @('-m', 'evals.run_evals', '--base-url', $Url) $Backend
  } finally { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
  exit 0
}

# ---------------------------------------------------------------- normal run
Write-Step "Starting Twiggy Genie at $Url (UI, /api, /mcp and the order simulator). Press Ctrl+C to stop."
$opener = $null
if (-not $NoBrowser) {
  $opener = Start-Job -ArgumentList $Url -ScriptBlock {
    param($u)
    for ($i = 0; $i -lt 90; $i++) {
      try { $r = Invoke-WebRequest -UseBasicParsing -Uri "$u/api/health" -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process $u; return } } catch { Start-Sleep -Milliseconds 700 }
    }
  }
}
Push-Location $Backend
try {
  $ErrorActionPreference = 'Continue'
  $LogFile = Join-Path $Root 'twiggy.log'
  & $VenvPy @uvArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
} finally {
  Pop-Location
  if ($opener) { Stop-Job $opener -ErrorAction SilentlyContinue; Remove-Job $opener -Force -ErrorAction SilentlyContinue }
  Write-Host 'Stopped.'
}
