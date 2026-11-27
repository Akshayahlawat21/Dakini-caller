$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$TokensPath = "$RepoRoot\.local\preview\tokens.json"

Write-Host "=== Dakini Caller Admin Web Preview Starter ==="
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health/ready" -TimeoutSec 3
    if (-not $health.database_healthy) {
        Write-Error "Backend reports database unhealthy: $($health.details). Fix PostgreSQL before launching Admin Web."
        exit 1
    }
    Write-Host "Backend API ready (DB latency: $($health.latency_ms)ms)"
} catch {
    Write-Error "Dakini Backend is NOT reachable on http://127.0.0.1:8000/api/v1/health/ready. Start backend first with .\scripts\start_preview_backend.ps1"
    exit 1
}

if (Test-Path $TokensPath) {
    $tokens = Get-Content $TokensPath -Raw | ConvertFrom-Json
    Write-Host ""
    Write-Host "Use Development Mode -> Sign in with Bearer JWT on http://localhost:3000/login"
    Write-Host "Preview Admin Email : $($tokens.admin_email)"
    Write-Host "Admin Bearer Token  : $($tokens.admin_bearer_token)"
    Write-Host ""
}

Push-Location "$RepoRoot\admin-web"
try {
    npm run dev
} finally {
    Pop-Location
}
