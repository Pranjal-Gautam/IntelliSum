$ErrorActionPreference = 'Stop'

# Starts the upstream Kokoro-FastAPI local CPU server for IntelliSum.
# This launcher deliberately pins Python 3.12: the pinned spaCy 3.8.5 dependency
# has a CPython 3.12 Windows x64 wheel, while it tries to compile from source on 3.13.
$toolsDir = $PSScriptRoot
$repoDir = Join-Path $toolsDir 'kokoro-fastapi'

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git was not found. Install Git for Windows from https://git-scm.com/download/win, reopen PowerShell, and run this script again."
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "uv is required by the Kokoro-FastAPI CPU launcher." -ForegroundColor Yellow
    Write-Host 'Install it with:' -ForegroundColor Yellow
    Write-Host 'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"' -ForegroundColor Cyan
    Write-Host 'Close and reopen PowerShell after installation, then run this script again.' -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path (Join-Path $repoDir 'start-cpu.ps1'))) {
    if (Test-Path $repoDir) {
        throw "The Kokoro directory exists but start-cpu.ps1 is missing: $repoDir. Rename or remove only tools\kokoro-fastapi and rerun this script."
    }
    Write-Host 'Downloading Kokoro-FastAPI source into tools\kokoro-fastapi…' -ForegroundColor Cyan
    git clone https://github.com/remsky/Kokoro-FastAPI.git $repoDir
    if ($LASTEXITCODE -ne 0) { throw 'Git clone failed. Check your internet connection and try again.' }
}

# Pin the separate Kokoro environment to a supported interpreter. This does NOT
# change or delete IntelliSum's backend\.venv.
Write-Host 'Selecting Python 3.12 for Kokoro (separate from IntelliSum backend)…' -ForegroundColor Cyan
& uv python install 3.12
if ($LASTEXITCODE -ne 0) { throw 'Could not install managed Python 3.12 with uv.' }
Set-Content -Path (Join-Path $repoDir '.python-version') -Value '3.12' -Encoding ascii

# Discard only Kokoro's own stale virtual environment if it was created under
# Python 3.13/3.14. The backend virtual environment and database are untouched.
$kokoroVenvCfg = Join-Path $repoDir '.venv\pyvenv.cfg'
if (Test-Path $kokoroVenvCfg) {
    $cfgText = Get-Content $kokoroVenvCfg -Raw
    if ($cfgText -notmatch '(?m)^version(?:_info)?\s*=\s*3\.12(?:\.|\s|$)') {
        Write-Host 'Removing Kokoro-only environment created with an incompatible Python version…' -ForegroundColor Yellow
        Remove-Item -Recurse -Force (Join-Path $repoDir '.venv')
    }
}

Write-Host ''
Write-Host 'Starting local Kokoro TTS on http://127.0.0.1:8880' -ForegroundColor Green
Write-Host 'Keep this terminal open while IntelliSum generates audio or video.' -ForegroundColor Green
Write-Host 'First start may take several minutes to install dependencies and fetch model files.' -ForegroundColor Green
Write-Host 'When the API is ready, click Test API in IntelliSum.' -ForegroundColor Green
Write-Host ''

# If launched from an activated app virtual environment, prevent uv from
# mistaking that environment for Kokoro's. Restore it afterwards.
$previousVirtualEnv = $env:VIRTUAL_ENV
Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
Push-Location $repoDir
try {
    & (Join-Path $repoDir 'start-cpu.ps1')
} finally {
    Pop-Location
    if ($null -ne $previousVirtualEnv) { $env:VIRTUAL_ENV = $previousVirtualEnv }
}
