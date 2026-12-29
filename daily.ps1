param([string]$Snapshot = "private/today.json")
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath $Snapshot)) { throw "Missing private snapshot" }
if ((Get-Content -LiteralPath $Snapshot -Raw -Encoding utf8 | ConvertFrom-Json).sample -ne $false) {throw "Expected operational input"}
& .\.venv\Scripts\python.exe -m bots --db data/operations.db run $Snapshot
exit $LASTEXITCODE
