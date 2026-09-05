# HealthPass frontend launcher (Windows PowerShell)
# Right-click > Run with PowerShell, or:  powershell -ExecutionPolicy Bypass -File start-frontend.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "frontend")

if (-not (Test-Path "node_modules")) {
    Write-Host "==> Installing npm dependencies..." -ForegroundColor Cyan
    npm install
}

Write-Host "==> Starting frontend at http://localhost:5173" -ForegroundColor Green
npm run dev
