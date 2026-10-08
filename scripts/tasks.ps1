<#
.SYNOPSIS
  AREL Asistan görev betiği (Windows PowerShell) — Makefile'daki komutların karşılığı.

.EXAMPLE
  .\scripts\tasks.ps1 install
  .\scripts\tasks.ps1 dev
  .\scripts\tasks.ps1 crawl -Katman 1
  .\scripts\tasks.ps1 eval
  .\scripts\tasks.ps1 test
  .\scripts\tasks.ps1 simulate -Doc 5 [-Revert]
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("help", "install", "dev", "backend", "frontend", "crawl", "crawl-cli", "reprocess", "status",
                 "simulate", "purge", "models", "eval", "eval-ragas", "test", "build-frontend",
                 "docker-up", "docker-down", "docker-logs")]
    [string]$Task = "help",
    [string]$Katman = "all",
    [int]$Doc = 0,
    [switch]$Revert,
    [string]$Api = "http://localhost:8000"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"

function Get-AdminToken {
    $envFile = Join-Path $Root ".env"
    if (Test-Path $envFile) {
        $line = Get-Content $envFile | Where-Object { $_ -match '^ADMIN_TOKEN=' } | Select-Object -First 1
        if ($line) { return $line.Substring("ADMIN_TOKEN=".Length) }
    }
    return ""
}

function Invoke-InDirectory([string]$dir, [scriptblock]$block) {
    Push-Location $dir
    try { & $block } finally { Pop-Location }
}

switch ($Task) {
    "help" {
        Get-Help $PSCommandPath -Examples
    }
    "install" {
        if (-not (Test-Path (Join-Path $Root ".venv"))) { py -3.11 -m venv (Join-Path $Root ".venv") }
        $Py = Join-Path $Root ".venv\Scripts\python.exe"
        & $Py -m pip install --upgrade pip
        # GPU (NVIDIA) varsa cu128, yoksa cpu tekerleği
        $variant = "cpu"
        if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { $variant = "cu128" }
        & $Py -m pip install --index-url "https://download.pytorch.org/whl/$variant" torch==2.11.0
        & $Py -m pip install -r (Join-Path $Backend "requirements.txt")
        Invoke-InDirectory $Frontend { npm install }
    }
    "backend" { Invoke-InDirectory $Backend { & $Py -m uvicorn app.main:app --reload --port 8000 } }
    "frontend" { Invoke-InDirectory $Frontend { npm run dev } }
    "dev" {
        $b = Start-Process -PassThru -WorkingDirectory $Backend -FilePath $Py -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"
        Write-Host "Backend başlatıldı (PID $($b.Id)) -> http://localhost:8000"
        Invoke-InDirectory $Frontend { npm run dev }
    }
    "crawl" {
        $healthy = $false
        try { Invoke-RestMethod "$Api/health" -TimeoutSec 3 | Out-Null; $healthy = $true } catch {}
        if ($healthy) {
            $token = Get-AdminToken
            $body = @{ katman = $Katman } | ConvertTo-Json
            Invoke-RestMethod -Method Post -Uri "$Api/api/admin/crawl" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body $body
        } else {
            Invoke-InDirectory $Backend { & $Py -m app.cli crawl --katman $Katman }
        }
    }
    "crawl-cli" { Invoke-InDirectory $Backend { & $Py -m app.cli crawl --katman $Katman } }
    "reprocess" { Invoke-InDirectory $Backend { & $Py -m app.cli reprocess --katman $Katman } }
    "status" { Invoke-InDirectory $Backend { & $Py -m app.cli status } }
    "simulate" {
        $cliArgs = @("-m", "app.cli", "simulate-change", "--document-id", "$Doc")
        if ($Revert) { $cliArgs += "--revert" }
        Invoke-InDirectory $Backend { & $Py @cliArgs }
    }
    "purge" { Invoke-InDirectory $Backend { & $Py -m app.cli purge-invalid --errors } }
    "models" { Invoke-InDirectory $Backend { & $Py -m app.cli download-models } }
    "eval" { Invoke-InDirectory $Backend { & $Py eval/run_eval.py } }
    "eval-ragas" { Invoke-InDirectory $Backend { & $Py eval/run_eval.py --ragas } }
    "test" { Invoke-InDirectory $Backend { & $Py -m pytest } }
    "build-frontend" { Invoke-InDirectory $Frontend { npm run build } }
    "docker-up" {
        Invoke-InDirectory $Root { docker compose up --build -d }
        Write-Host "Arayüz: http://localhost:8080  ·  API: http://localhost:8000/docs"
    }
    "docker-down" { Invoke-InDirectory $Root { docker compose down } }
    "docker-logs" { Invoke-InDirectory $Root { docker compose logs -f backend } }
}
