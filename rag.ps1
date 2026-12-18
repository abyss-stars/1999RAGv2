param(
    [Parameter(Mandatory, Position=0)]
    [ValidateSet("init","start","stop","status","import","publish")]
    [string]$Action,
    [ValidatePattern('^rag1999v2(-test-[a-z0-9]+)?$')]
    [string]$Project = "rag1999v2",
    [string]$Source
)
$ErrorActionPreference = 'Stop'
function Invoke-RagCompose {
    docker compose --project-name $Project --file compose.yaml @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed ($LASTEXITCODE)" }
}
Push-Location -LiteralPath $PSScriptRoot
try {
    docker compose version | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose required' }
    docker info --format '{{.ServerVersion}}' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop in Linux mode' }
    if ($Action -eq 'init' -and !(Test-Path -LiteralPath .env)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $key = [BitConverter]::ToString($bytes).Replace('-','')
        $content = (Get-Content .env.example -Raw).Replace('POSTGRES_PASSWORD=',"POSTGRES_PASSWORD=$key")
        New-Item -Path .env -ItemType File -Value $content | Out-Null
    }
    if (!(Test-Path -LiteralPath .env)) { throw 'Run .\rag.ps1 init first' }
    Invoke-RagCompose config --quiet
    switch ($Action) {
        'publish' {
            if (!$Source) { throw 'Specify -Source with the locked edition directory' }
            $dir = Get-Item -LiteralPath $Source
            if (!(Test-Path -LiteralPath (Join-Path $dir.FullName 'm2.lock.json'))) { throw 'Missing edition lock' }
            Invoke-RagCompose run --rm --no-deps -v "$($dir.FullName):/input:ro" migrate python -m rag1999.entrypoints.build /input --publish
        }
        'import' {
            if (!$Source) { throw 'Specify -Source with the mainline directory' }
            $dir = Get-Item -LiteralPath $Source
            if (!$dir.PSIsContainer) { throw 'Expected a source directory' }
            Invoke-RagCompose run --rm --no-deps -v "$($dir.FullName):/input:ro" migrate python -m rag1999.entrypoints.ingest --source /input
        }
        'init' {
            Invoke-RagCompose build app
            Invoke-RagCompose up -d --wait db
            Invoke-RagCompose run --rm --no-deps migrate
            Write-Output 'Ready. Run .\rag.ps1 start'
        }
        'start' {
            Invoke-RagCompose up -d --wait --wait-timeout 150
            Invoke-RagCompose port app 8000
        }
        'status' { Invoke-RagCompose ps -a }
        'stop' { Invoke-RagCompose stop }
    }
} finally { Pop-Location }
