$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PgIsReady = "$env:LOCALAPPDATA\Programs\pgsql\bin\pg_isready.exe"

Write-Host "=== Dakini Caller Preview Backend Starter ==="
if (Test-Path $PgIsReady) {
    & $PgIsReady -h 127.0.0.1 -p 5433
    if ($LASTEXITCODE -ne 0) {
        Write-Error "PostgreSQL cluster on 127.0.0.1:5433 is NOT running. Start isolated cluster first: & `"$env:LOCALAPPDATA\Programs\pgsql\bin\postgres.exe`" -D `"$RepoRoot\.local\pgdata`" -p 5433"
        exit 1
    }
}

$py = if (Test-Path "$RepoRoot\backend\.venv\Scripts\python.exe") {
    "$RepoRoot\backend\.venv\Scripts\python.exe"
} else {
    (Get-Command python).Source
}

Write-Host "Verifying PostgreSQL connectivity, seeding [DEMO PREVIEW] tenant, and launching FastAPI (0.0.0.0:8000)..."
& $py "$RepoRoot\scripts\preview_seed_and_jwks.py"
