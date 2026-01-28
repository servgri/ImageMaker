$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Req = Join-Path $Root "requirements.txt"
$VenvPip = Join-Path $Root ".venv\Scripts\pip.exe"

if (-not (Test-Path $Req)) {
    Write-Error "requirements.txt not found at $Req"
}

Write-Host "Installing from: $Req"
if (Test-Path $VenvPip) {
    & $VenvPip install -r $Req
} else {
    pip install -r $Req
}

Write-Host "Done. Set OPENROUTER_API_KEY and/or HF_TOKEN in .env."
