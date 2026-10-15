<#
.SYNOPSIS
    AREL Asistan'ı Docker olmadan başlatır (arka planda, pencere açmadan).
.DESCRIPTION
    - Uygulama zaten çalışıyorsa yalnızca tarayıcıyı açar.
    - Arayüz (frontend) kodu değiştiyse önce yeniden derler (Node.js gerekir).
    - Backend http://localhost:8000 adresinde hem API'yi hem arayüzü sunar.
    - Zamanlanmış taramalar uygulama açık olduğu sürece kendiliğinden çalışır; bilgisayar kapalıyken
      kaçırılanlar açılışta telafi edilir.
.PARAMETER Arka
    Tarayıcıyı açma (Windows açılışında otomatik başlatma için).
#>
param([switch]$Arka)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$LogDir = Join-Path $Root "data\logs"
$Url = "http://localhost:8000"

function Test-Ready {
    try { return ((Invoke-RestMethod "$Url/health" -TimeoutSec 3).ready -eq $true) } catch { return $false }
}
function Test-Running {
    try { Invoke-RestMethod "$Url/health" -TimeoutSec 3 | Out-Null; return $true } catch { return $false }
}

if (-not (Test-Path $Py)) {
    Write-Host "Python sanal ortamı bulunamadı ($Py). README'deki 'Docker'sız yerel kurulum' adımlarını uygulayın." -ForegroundColor Red
    if (-not $Arka) { Read-Host "Kapatmak için Enter" }
    exit 1
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host ".env dosyası yok: .env.example dosyasını .env adıyla kopyalayıp anahtarları girin." -ForegroundColor Red
    if (-not $Arka) { Read-Host "Kapatmak için Enter" }
    exit 1
}

if (Test-Running) {
    Write-Host "AREL Asistan zaten çalışıyor."
} else {
    # Arayüz derlemesi yoksa veya kaynak kod daha yeniyse yeniden derle
    $index = Join-Path $Frontend "dist\index.html"
    $needBuild = -not (Test-Path $index)
    if (-not $needBuild) {
        $built = (Get-Item $index).LastWriteTime
        $newer = Get-ChildItem (Join-Path $Frontend "src"), (Join-Path $Frontend "index.html") -Recurse -File |
            Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 1
        $needBuild = $null -ne $newer
    }
    if ($needBuild) {
        if (Get-Command npm -ErrorAction SilentlyContinue) {
            Write-Host "Arayüz derleniyor..."
            Push-Location $Frontend
            try {
                if (-not (Test-Path "node_modules")) { npm ci --no-audit --no-fund | Out-Host }
                npm run build | Out-Host
            } finally { Pop-Location }
        } elseif (-not (Test-Path $index)) {
            Write-Host "Uyarı: Node.js bulunamadı ve arayüz derlemesi yok; yalnızca API çalışacak." -ForegroundColor Yellow
        }
    }

    New-Item -ItemType Directory -Force $LogDir | Out-Null
    $log = Join-Path $LogDir "arel.log"
    if ((Test-Path $log) -and ((Get-Item $log).Length -gt 20MB)) { Move-Item $log "$log.1" -Force }
    $env:PYTHONUTF8 = "1"
    # Modeller indirilmişse her açılışta Hugging Face'e "yeni sürüm var mı?" diye sorma (açılışı birkaç sn kısaltır,
    # internet yavaşken/yokken takılmayı önler)
    if (Test-Path (Join-Path $Root "data\hf_cache\hub")) { $env:HF_HUB_OFFLINE = "1" }
    # Telefondan erişim açıksa (.env: LAN_ACCESS=true) yerel ağa, değilse yalnızca bu bilgisayara açılır
    $lan = Select-String -Path (Join-Path $Root ".env") -Pattern '^\s*LAN_ACCESS\s*=\s*(true|1|yes)\s*$' -Quiet
    $BindHost = if ($lan) { "0.0.0.0" } else { "127.0.0.1" }
    # cmd /c dıştaki tırnak çiftini siler; komutun tamamı bir kat daha tırnaklanır
    $cmd = "`"`"$Py`" -m uvicorn app.main:app --host $BindHost --port 8000 >> `"$log`" 2>&1`""
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $cmd -WorkingDirectory $Backend -WindowStyle Hidden
    Write-Host "AREL Asistan başlatılıyor (modeller yükleniyor, ~1 dakika)..."
}

$deadline = (Get-Date).AddMinutes(5)
while (-not (Test-Ready)) {
    if ((Get-Date) -gt $deadline) {
        Write-Host "Uygulama 5 dakikada hazır olmadı. Günlük: $LogDir\arel.log" -ForegroundColor Red
        if (-not $Arka) { Read-Host "Kapatmak için Enter" }
        exit 1
    }
    Start-Sleep -Seconds 2
}
Write-Host "Hazır: $Url" -ForegroundColor Green
if (-not $Arka) { Start-Process $Url }
