# Starts ONLY the isolated Dakini Caller PostgreSQL 16.4 cluster on port 5433.
$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$pgBin = Join-Path $env:LOCALAPPDATA "Programs\pgsql\bin"
$pgData = Join-Path $repoRoot ".local\pgdata"
$pgLog = Join-Path $repoRoot ".local\pg.log"

if (-not (Test-Path (Join-Path $pgData "PG_VERSION"))) {
    throw "Isolated cluster not initialized at $pgData."
}

& "$pgBin\pg_ctl.exe" -D $pgData -l $pgLog -o "-p 5433" start
& "$pgBin\pg_isready.exe" -h 127.0.0.1 -p 5433
