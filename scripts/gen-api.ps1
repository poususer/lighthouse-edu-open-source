$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '../web')
try {
    if (-not (Test-Path 'node_modules/openapi-typescript')) {
        npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the locked generator dependencies.' }
    }
    npm.cmd run gen-api
    if ($LASTEXITCODE -ne 0) { throw 'API generation failed.' }
} finally {
    Pop-Location
}
