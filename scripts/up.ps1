$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    docker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker Engine is unavailable.' }

    if (-not (Test-Path -LiteralPath '.env')) {
        Copy-Item -LiteralPath '.env.example' -Destination '.env' -ErrorAction Stop
        Write-Host 'Created .env. Dify remains disabled until its optional values are set.'
    }

    docker compose up -d --build --wait --wait-timeout 240
    if ($LASTEXITCODE -ne 0) { throw 'Compose build or health check failed.' }

    docker compose logs --no-color bootstrap-admin
    if ($LASTEXITCODE -ne 0) { throw 'Could not read administrator bootstrap logs.' }
    Write-Host 'Web http://localhost:13000/ | Site http://localhost:13000/site | API http://localhost:8000/docs'
    Write-Host 'Optional data: docker compose --profile tools run --rm seed'
} finally {
    Pop-Location
}
