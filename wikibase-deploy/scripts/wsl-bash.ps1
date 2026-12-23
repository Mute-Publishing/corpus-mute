# Run one of the Bash scripts in this folder inside the default WSL distribution, where Docker is
# installed. Used by local-load.ps1 and sync-env.ps1; on Linux call the .sh scripts directly.
param(
    [Parameter(Mandatory)][string]$Script,
    [string[]]$Arguments = @()
)
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw "WSL is not installed. See 'Docker without Docker Desktop' in wikibase-deploy\README.md."
}
$oldWslEnv = $env:WSLENV
try {
    # Pass the uploader's optional variables through to Linux (/p converts the path). Only those that
    # are set: WSL turns unset ones into empty strings.
    $pass = @("LIMIT", "OFFSET", "COVERS_DIR/p") | Where-Object { [Environment]::GetEnvironmentVariable(($_ -split '/')[0]) }
    $env:WSLENV = (@($oldWslEnv) + @($pass) | Where-Object { $_ }) -join ":"
    & wsl.exe --cd (Split-Path -Parent $PSScriptRoot) --exec bash "scripts/$Script" @Arguments
    $code = $LASTEXITCODE
}
finally { $env:WSLENV = $oldWslEnv }
exit $code
