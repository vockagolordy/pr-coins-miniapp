param([switch]$Format)

$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $ruff = '.\.venv\Scripts\ruff.exe'
    if ($Format) {
        & $ruff format .
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        npm.cmd --prefix apps/web run format
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    & $ruff check .
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    & $ruff format --check .
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    npm.cmd --prefix apps/web run lint
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    npm.cmd --prefix apps/web run format:check
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
