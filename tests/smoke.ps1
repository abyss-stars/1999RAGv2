# Run in a fresh checkout dedicated to integration testing.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$project = 'rag1999v2-test-' + [guid]::NewGuid().ToString('N').Substring(0,8)
$start = Join-Path $root 'rag.ps1'
Push-Location $root
try {
    if (Test-Path .env) { throw 'Use a fresh checkout without .env' }
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
    $listener.Start()
    $env:RAG_HTTP_PORT = [string]$listener.LocalEndpoint.Port
    $listener.Stop()
    $base = "http://127.0.0.1:$env:RAG_HTTP_PORT"
    Write-Host "Testing $project $base"
    & $start init -Project $project
    $before = (Get-FileHash .env).Hash
    & $start start -Project $project
    if ((Invoke-RestMethod "$base/api/health").sample_count -ne 3) { throw 'Missing samples' }
    if (@((Invoke-RestMethod "$base/api/samples?q=%E7%81%AF")).Count -ne 2) { throw 'Wrong literal matches' }
    $bindings = docker compose -p $project port app 8000
    if ($bindings -ne "127.0.0.1:$env:RAG_HTTP_PORT") { throw 'Not loopback only' }
    $db = docker compose -p $project ps -q db
    if ((docker inspect --format '{{len .HostConfig.PortBindings}}' $db) -ne '0') { throw 'Published DB' }
    docker compose -p $project exec -T db psql -U rag1999 -d rag1999 -v ON_ERROR_STOP=1 -c "insert into demo_samples values (99,'smoke','persistent-marker')"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot write marker' }
    & $start stop -Project $project
    & $start init -Project $project
    if ($before -ne (Get-FileHash .env).Hash) { throw 'Config overwritten' }
    & $start start -Project $project
    if ((Invoke-RestMethod "$base/api/health").sample_count -ne 4) { throw 'Lost data or repeated seed' }
    if ((Invoke-RestMethod "$base/api/samples?q=persistent-marker")[0].id -ne 99) { throw 'Lost marker' }
    Write-Host "PASS $project $base"
} finally {
    if (Test-Path .env) {
        docker compose -p $project down --volumes
    }
    Pop-Location
}
