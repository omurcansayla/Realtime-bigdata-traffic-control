param([string]$SumoHome)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot

if (-not $SumoHome) {
    $candidates = @(
        $env:SUMO_HOME,
        [Environment]::GetEnvironmentVariable('SUMO_HOME', 'User'),
        (Join-Path $env:LOCALAPPDATA 'Programs\SUMO\sumo-win64-1.29.0'),
        (Join-Path $env:ProgramFiles 'SUMO')
    )
    $SumoHome = $candidates | Where-Object {
        $_ -and (Test-Path -LiteralPath (Join-Path $_ 'bin\sumo.exe'))
    } | Select-Object -First 1
}
if (-not $SumoHome -or -not (Test-Path -LiteralPath (Join-Path $SumoHome 'bin\sumo.exe'))) {
    throw 'SUMO not found. Specify its installation directory using -SumoHome.'
}
$SumoHome = (Resolve-Path -LiteralPath $SumoHome).Path
$sumoBin = Join-Path $SumoHome 'bin'
$gitBin = Join-Path $env:LOCALAPPDATA 'Programs\Git\MinGit\cmd'
$toolPaths = @($sumoBin)
if (Test-Path -LiteralPath (Join-Path $gitBin 'git.exe')) {
    $toolPaths += $gitBin
}

[Environment]::SetEnvironmentVariable('SUMO_HOME', $SumoHome, 'User')
$userPath = @([Environment]::GetEnvironmentVariable('Path', 'User') -split ';' | Where-Object { $_ })
foreach ($toolPath in $toolPaths) {
    if ($userPath -notcontains $toolPath) { $userPath += $toolPath }
    if (($env:Path -split ';') -notcontains $toolPath) { $env:Path = "$toolPath;$env:Path" }
}
[Environment]::SetEnvironmentVariable('Path', ($userPath -join ';'), 'User')
$env:SUMO_HOME = $SumoHome
& (Join-Path $sumoBin 'sumo.exe') --version | Select-Object -First 1

$envFile = Join-Path $repo '.env'
if (-not (Test-Path -LiteralPath $envFile)) {
    $clusterId = [Convert]::ToBase64String([Guid]::NewGuid().ToByteArray()).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    $settings = (Get-Content -LiteralPath (Join-Path $repo '.env.example') -Raw).
        Replace('4L6g3nShT-eMCtK--X86sw', $clusterId).
        Replace('traffic-local-development', [Guid]::NewGuid().ToString('N')).
        Replace('grafana-local-development', [Guid]::NewGuid().ToString('N'))
    Set-Content -LiteralPath $envFile -Value $settings -Encoding utf8
}

Push-Location $repo
try {
    docker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Invalid Docker Compose configuration.' }
    docker compose up -d --wait --wait-timeout 300 kafka spark-master spark-worker clickhouse grafana
    if ($LASTEXITCODE -ne 0) { throw 'Docker services did not start. Run docker compose logs to diagnose.' }
    docker compose ps

    docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:19092 --list
    if ($LASTEXITCODE -ne 0) { throw 'Kafka broker check failed.' }
    docker compose exec -T clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --database "$CLICKHOUSE_DB" --query "SELECT 1"'
    if ($LASTEXITCODE -ne 0) { throw 'ClickHouse query failed.' }
    docker compose exec -T spark-master /opt/spark/bin/spark-submit --master spark://spark-master:7077 --conf spark.driver.host=spark-master --conf spark.driver.bindAddress=0.0.0.0 --executor-memory 512m --executor-cores 1 --total-executor-cores 1 /opt/traffic/spark_streaming/smoke_test.py
    if ($LASTEXITCODE -ne 0) { throw 'Spark smoke test failed.' }

    $composeConfig = docker compose config --format json | ConvertFrom-Json
    $grafana = $composeConfig.services.grafana.environment
    $grafanaEndpoint = (docker compose port grafana 3000).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Could not determine the Grafana endpoint.' }
    $basicAuth = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("$($grafana.GF_SECURITY_ADMIN_USER):$($grafana.GF_SECURITY_ADMIN_PASSWORD)"))
    $health = Invoke-RestMethod -Uri "http://$grafanaEndpoint/api/datasources/uid/traffic-clickhouse/health" -Headers @{ Authorization = "Basic $basicAuth" } -TimeoutSec 30
    if ($health.status -ne 'OK') { throw "Grafana ClickHouse data source check failed: $($health.message)" }
    Write-Host 'PASS: Kafka, Spark, ClickHouse and Grafana are ready.' -ForegroundColor Green
    Write-Host "Grafana: http://$grafanaEndpoint (credentials in .env)"
} finally {
    Pop-Location
}
