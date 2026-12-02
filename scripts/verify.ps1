[CmdletBinding(DefaultParameterSetName='Smoke')]
param(
    [Parameter(ParameterSetName='Smoke')][switch]$Smoke,
    [Parameter(Mandatory, ParameterSetName='Module')][string]$Module,
    [Parameter(Mandatory, ParameterSetName='Scenario')][ValidateSet('A','B','C')][string]$Scenario,
    [Parameter(Mandatory, ParameterSetName='All')][switch]$All
)

$ErrorActionPreference = 'Stop'
if ($PSCmdlet.ParameterSetName -eq 'Module' -and $Module -in 'auth','lead','notification','admin','profiling','daily-report','student-services','psych-care','course','event','course-event','internal','material') {
    Push-Location (Join-Path $PSScriptRoot '..')
    try {
        $paths = @("tests/$Module")
        $mounts = @()
        if ($Module -eq 'course-event') {
            $paths = @('tests/course', 'tests/event')
        }
        if ($Module -eq 'psych-care') {
            $paths = @('tests/academic', 'tests/psych')
        }
        if ($Module -eq 'student-services') {
            $paths = @('tests/student_service')
        }
        if ($Module -eq 'daily-report') {
            $paths = @('tests/report', 'tests/todo')
        }
        if ($Module -eq 'profiling') {
            $paths = @('tests/file', 'tests/profile')
            foreach ($name in 'PROFILE_SAMPLES','PROFILE_GOLD') {
                $source = [Environment]::GetEnvironmentVariable($name)
                if ($source) {
                    $resolved = (Resolve-Path -LiteralPath $source).Path
                    $target = "/tmp/$name.json"
                    $mounts += @('--volume', "${resolved}:${target}:ro", '--env', "$name=$target")
                }
            }
        }
        docker compose run --rm --build --no-deps -T @mounts api python -m pytest -q -rs @paths
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}
if ($PSCmdlet.ParameterSetName -ne 'Smoke') {
    throw 'STUB: module, scenario and full verification are scheduled for M15.'
}

Push-Location (Join-Path $PSScriptRoot '..')
try {
    $passed = 0
    $failed = 0
    foreach ($service in 'mysql','api','web') {
        try {
            $id = docker compose ps -q $service
            if ($LASTEXITCODE -ne 0 -or -not $id) { throw 'container missing' }
            $health = docker inspect --format '{{.State.Health.Status}}' $id
            if ($LASTEXITCODE -ne 0 -or $health -ne 'healthy') { throw "health: $health" }
            Write-Host "PASS $service"
            $passed++
        } catch {
            Write-Host "FAIL $service - $_"
            $failed++
        }
    }
    foreach ($url in 'http://localhost:8000/healthz','http://localhost:13000/') {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri $url
            if ($response.StatusCode -ne 200) { throw "HTTP $($response.StatusCode)" }
            if ($url.EndsWith('/healthz')) {
                $body = $response.Content | ConvertFrom-Json
                if ($body.status -cne 'ok' -or @($body.PSObject.Properties).Count -ne 1) {
                    throw 'unexpected health response'
                }
            }
            Write-Host "PASS $url"
            $passed++
        } catch {
            Write-Host "FAIL $url - $_"
            $failed++
        }
    }
    Write-Output "smoke $passed/5 passed, $failed failed"
    if ($failed) { exit 1 }
} finally {
    Pop-Location
}
