param(
    [ValidateSet("S1","S2","S3")][string]$Scenario = "S2",
    [ValidateSet("fixed","threshold","madqn","qmix","mappo")][string]$Algorithm = "threshold",
    [int]$Seed = 42,
    [int]$Duration = 600
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $python = Join-Path $repo ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) {
        throw "The Python virtual environment is missing. See README.md."
    }
    docker compose up -d --no-build --pull never kafka kafka-init spark-master spark-worker clickhouse grafana spark-stream decision-service
    if ($LASTEXITCODE -ne 0) {
        throw "Cached Docker services could not start. Check docker compose ps -a."
    }
    & $python -m producer.live --scenario $Scenario --algorithm $Algorithm --seed $Seed --duration $Duration
    if ($LASTEXITCODE -ne 0) {
        throw "The live simulation failed. Check docker compose logs spark-stream decision-service."
    }
} finally {
    Pop-Location
}
