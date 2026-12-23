# Sync the wiki CONTENT between LOCAL (localhost:8091) and PRODUCTION (corpus.metamute.org).
# Windows wrapper: the work is done by sync-env.sh in WSL (on Linux, run that script directly).
# Read the notes at the top of sync-env.sh first: this replaces the whole content of the target.
#
#   .\scripts\sync-env.ps1 -Direction LocalToProd            # publish local content to the server
#   .\scripts\sync-env.ps1 -Direction ProdToLocal            # refresh local from the server
#   .\scripts\sync-env.ps1 -Direction LocalToProd -DryRun    # dump + compare counts only, change no content
param(
    [Parameter(Mandatory)][ValidateSet("LocalToProd", "ProdToLocal")][string]$Direction,
    [switch]$DryRun,
    [string]$ProdHost = "178.105.222.174",
    [string]$ProdUser = "root",
    [string]$ProdKey = "$env:USERPROFILE\.ssh\id_wikibase_sync"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $ProdKey)) { throw "SSH key not found: $ProdKey" }
$key = & wsl.exe --exec wslpath -a ((Resolve-Path $ProdKey).Path -replace '\\', '/')
if ($LASTEXITCODE -ne 0) { throw "could not convert the key path for WSL: $ProdKey" }

$arguments = @($(if ($Direction -eq "LocalToProd") { "local-to-prod" } else { "prod-to-local" }))
if ($DryRun) { $arguments += "--dry-run" }
$arguments += "--host", $ProdHost, "--user", $ProdUser, "--key", $key
& "$PSScriptRoot\wsl-bash.ps1" -Script "sync-env.sh" -Arguments $arguments
exit $LASTEXITCODE
