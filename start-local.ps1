param([string]$QdrantDirectory = 'D:\Tools\QDrant')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Test-RagService([string]$Url) {
    try {
        $null = Invoke-RestMethod -Uri $Url -TimeoutSec 4
        return $true
    } catch { return $false }
}
$env:QDRANT_URL = 'http://127.0.0.1:6333'
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
if (!(Test-RagService "$env:QDRANT_URL/collections")) {
    $env:QDRANT__SERVICE__HOST = '127.0.0.1'
    $env:QDRANT__TELEMETRY_DISABLED = 'true'
    Start-Process -FilePath (Join-Path $QdrantDirectory 'qdrant.exe') -WorkingDirectory $QdrantDirectory -WindowStyle Hidden
}
if (!(Test-RagService "$env:OLLAMA_URL/api/version")) {
    Start-Process -FilePath (Get-Command ollama.exe).Source -ArgumentList 'serve' -WindowStyle Hidden
}
foreach ($url in @("$env:QDRANT_URL/collections", "$env:OLLAMA_URL/api/version")) {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        if (Test-RagService $url) { break }
        Start-Sleep -Seconds 1
    }
    if ($attempt -eq 20) { throw "Local service did not start at $url" }
}
Write-Host 'Open http://127.0.0.1:8000/ui/'
if (!(Test-RagService 'http://127.0.0.1:8000/')) {
    & .\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000
}
