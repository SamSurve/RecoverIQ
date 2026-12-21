<#
.SYNOPSIS
    Safe PowerShell wrapper for scripts/demo_reset.py.
    Requires an explicit target SQLite path or PostgreSQL URL + schema.
    Never defaults to backend/recoveriq.db and refuses ENVIRONMENT=production.
.EXAMPLE
    .\scripts\demo_reset.ps1 -Target "demo\recoveriq_demo.db"
    .\scripts\demo_reset.ps1 -Target "demo\recoveriq_demo.db" -Force
#>
[CmdletBinding()]
param(
    [string]$Target,
    [string]$DatabaseUrl,
    [string]$Schema,
    [string]$BackupDir,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonScript = Join-Path $PSScriptRoot "demo_reset.py"

$PyArgs = @($PythonScript)
if ($Target) {
    $PyArgs += @("--target", $Target)
}
if ($DatabaseUrl) {
    $PyArgs += @("--database-url", $DatabaseUrl)
}
if ($Schema) {
    $PyArgs += @("--schema", $Schema)
}
if ($BackupDir) {
    $PyArgs += @("--backup-dir", $BackupDir)
}
if ($Force) {
    $PyArgs += "--force"
}

Push-Location $ProjectRoot
try {
    & python @PyArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
