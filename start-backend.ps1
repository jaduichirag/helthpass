# HealthPass backend launcher (Windows PowerShell)
# Right-click > Run with PowerShell, or:  powershell -ExecutionPolicy Bypass -File start-backend.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "backend")

Write-Host "==> Installing Python dependencies..." -ForegroundColor Cyan
pip install -r requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "==> Created .env from .env.example" -ForegroundColor Green
}

Write-Host "==> Seeding demo data (skips if already seeded)..." -ForegroundColor Cyan
python seed.py

Write-Host "==> Starting API at http://localhost:8000  (docs: /api/docs)" -ForegroundColor Green
uvicorn app.main:app --reload
