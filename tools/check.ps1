$ErrorActionPreference = 'Stop'
function Invoke-RagCheck {
    $cmd = $args[0]
    $params = $args[1..($args.Count - 1)]
    & $cmd @params
    if ($LASTEXITCODE -ne 0) { throw "Check failed: $cmd $params" }
}
Push-Location (Split-Path $PSScriptRoot)
try {
    Invoke-RagCheck uv sync --locked
    Invoke-RagCheck uv run --locked ruff check .
    Invoke-RagCheck uv run --locked pytest -q
    Invoke-RagCheck npm.cmd --prefix web ci --no-fund --no-audit
    Invoke-RagCheck uv run --locked python tools/openapi.py
    Invoke-RagCheck npm.cmd --prefix web run generate
    Invoke-RagCheck git diff --exit-code -- web/openapi.json web/src/api/generated/schema.ts
    Invoke-RagCheck npm.cmd --prefix web run build
} finally { Pop-Location }
