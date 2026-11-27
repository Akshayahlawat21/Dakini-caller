# Stops ONLY the isolated Dakini Caller PostgreSQL 16.4 cluster on port 5433.
$ErrorActionPreference = "Stop"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$pgBin = Join-Path $env:LOCALAPPDATA "Programs\pgsql\bin"
$pgData = Join-Path $repoRoot ".local\pgdata"

if (Test-Path (Join-Path $pgData "postmaster.pid")) {
    & "$pgBin\pg_ctl.exe" -D $pgData stop -m fast
} else {
    Write-Output "Isolated PostgreSQL cluster is not running."
}
