$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

$python = Join-Path $Root ".venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
& $python -m pip install -r requirements.txt

Write-Host "venv ready: $Root"
Write-Host "Copy .env.example to .env and set OPENROUTER_API_KEY and/or HF_TOKEN."
