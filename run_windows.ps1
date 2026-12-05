# PIXEL//TERMINAL — Windows PowerShell Quick Launcher
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AppArgs
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Enable UTF-8 console output for crisp box-drawing and extended palettes
chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = "1"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[PIXEL//TERMINAL] Creating virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
    & ".venv\Scripts\python.exe" -m pip install --upgrade pip
    & ".venv\Scripts\pip.exe" install -r requirements.txt
}

& ".venv\Scripts\python.exe" main.py @AppArgs
