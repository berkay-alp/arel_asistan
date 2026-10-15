<#
.SYNOPSIS
    AREL Asistan'ın eski sürümlerini (v1, v2, ...) güncel sürümün yanında açar.
.DESCRIPTION
    Her sürüm git etiketinden (v1, v2, ...) ayrı bir klasöre çıkarılır (.surumler\vN), arayüzü derlenir ve
    güncel verilerin bir kopyasıyla http://localhost:800N adresinde başlatılır (v1 -> 8001, v2 -> 8002 ...).
    Güncel sürüm http://localhost:8000 adresinde çalışmaya devam eder.
    Eski sürümler tarama yapmaz (zamanlayıcı kapalı) ve kendi veri kopyalarını kullanır; güncel verilere dokunmaz.
.PARAMETER Surum
    Açılacak sürüm (ör. v1). Verilmezse menü gösterilir.
.PARAMETER Arka
    Beklemeden arka planda başlatır; kapatmak için -Durdur.
.PARAMETER Durdur
    Açık eski sürümleri kapatır (-Surum ile yalnızca birini).
.PARAMETER Temizle
    Eski sürüm klasörlerini siler (gerektiğinde yeniden oluşturulur).
.PARAMETER Model
    Eski sürümün kullanacağı Gemini modeli (ör. gemini-3.5-flash-lite). İlk sürümlerde yedek model zinciri yoktur;
    .env'deki modelin günlük kotası dolduysa cevaplar "alıntı modu"na düşer, o zaman kotası olan bir model verin.
.EXAMPLE
    .\scripts\windows\surumler.ps1             # menü
    .\scripts\windows\surumler.ps1 -Surum v1   # v1'i aç
    .\scripts\windows\surumler.ps1 -Surum v1 -Model gemini-3.5-flash-lite
#>
param([string]$Surum, [switch]$Arka, [switch]$Durdur, [switch]$Temizle, [string]$Model)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Sunucu = Join-Path $PSScriptRoot "surum_sunucu.py"
$SurumDir = Join-Path $Root ".surumler"
$Guncel = "http://localhost:8000"

function Invoke-Native([scriptblock]$Komut, [string]$Hata) {
    # Yerel komutların stderr çıktısı (git ilerleme mesajları gibi) betiği durdurmasın; çıkış koduna bakılır
    $eski = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Komut } finally { $ErrorActionPreference = $eski }
    if ($LASTEXITCODE -ne 0) { throw $Hata }
}

function Get-Surumler {
    $satirlar = git -C $Root tag -l "v*" --format="%(refname:short)|%(contents:subject)"
    $liste = foreach ($satir in $satirlar) {
        $ad, $baslik = $satir -split "\|", 2
        if ($ad -match '^v(\d+)$') { [pscustomobject]@{ Ad = $ad; No = [int]$Matches[1]; Baslik = $baslik } }
    }
    @($liste | Sort-Object No)
}

function Test-Hazir([string]$Url) {
    try { return ((Invoke-RestMethod "$Url/health" -TimeoutSec 3).ready -eq $true) } catch { return $false }
}

function Get-SurumIslemleri([string]$Ad) {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
        $_.CommandLine -like "*surum_sunucu.py*" -and (-not $Ad -or $_.CommandLine -like "*--surum $Ad *")
    }
}

function Stop-Surum([string]$Ad) {
    $islemler = @(Get-SurumIslemleri $Ad)
    foreach ($p in $islemler) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
    return $islemler.Count
}

function Get-Cihaz {
    # Güncel sürüm de GPU'da olduğundan yeterli boş bellek yoksa eski sürüm işlemcide (daha yavaş) çalışır
    try {
        $bos = [int](nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1)
        if ($bos -ge 3000) { return "cuda" }
    } catch { }
    return "cpu"
}

function Set-SurumOrtami([string]$Veri) {
    # .env'deki anahtarlar (Gemini, yönetici anahtarı ...) aynen; veri, tarama ve ağ ayarları eski sürüme göre
    foreach ($satir in Get-Content (Join-Path $Root ".env") -Encoding UTF8) {
        # -cmatch (harfe duyarlı): Türkçe sistemde -match "I" harfini "ı" sayar ve GOOGLE_API_KEY gibi anahtarları kaçırır
        if ($satir -cmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $ad = $Matches[1]
            $deger = $Matches[2]
            if ($deger -match '^"(.*)"$' -or $deger -match "^'(.*)'$") { $deger = $Matches[1] }
            else { $deger = $deger -replace '\s+#.*$', '' }
            Set-Item "env:$ad" $deger
        }
    }
    $env:DATA_DIR = $Veri
    $env:HF_HOME = Join-Path $Root "data\hf_cache"
    # Modeller güncel sürümle ortak ve zaten indirilmiş: Hugging Face'e her açılışta sürüm sorma
    if (Test-Path (Join-Path $env:HF_HOME "hub")) { $env:HF_HUB_OFFLINE = "1" }
    $env:SCHEDULER_ENABLED = "false"
    $env:AUTO_CRAWL_ON_EMPTY = "false"
    $env:CATCH_UP_MISSED_CRAWLS = "false"
    $env:LAN_ACCESS = "false"
    $env:LOG_JSON = "false"
    $env:EMBEDDING_DEVICE = Get-Cihaz
    $env:PYTHONUTF8 = "1"
    if ($Model) { $env:LLM_MODEL = $Model }
}

function Initialize-Surum($S) {
    $dir = Join-Path $SurumDir $S.Ad
    if (-not (Test-Path (Join-Path $dir "backend"))) {
        Write-Host "$($S.Ad) ilk kez hazırlanıyor (kod çıkarılıyor)..."
        New-Item -ItemType Directory -Force $SurumDir | Out-Null
        Invoke-Native { git -C $Root worktree add --detach --force $dir $S.Ad | Out-Host } "$($S.Ad) çıkarılamadı"
    }
    $fe = Join-Path $dir "frontend"
    if (-not (Test-Path (Join-Path $fe "dist\index.html"))) {
        if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Arayüzü derlemek için Node.js (npm) gerekli." }
        $nm = Join-Path $fe "node_modules"
        if (-not (Test-Path $nm)) {
            # Paketler sürümler arasında aynı: güncel kopyaya bağlantı (junction) yeterli
            cmd /c mklink /J "$nm" "$(Join-Path $Root 'frontend\node_modules')" | Out-Null
        }
        Write-Host "$($S.Ad) arayüzü derleniyor..."
        Push-Location $fe
        try { Invoke-Native { npm run build | Out-Host } "$($S.Ad) arayüzü derlenemedi" } finally { Pop-Location }
    }
    # Her açılışta güncel verilerin taze bir kopyası (model önbelleği ve ham dosyalar hariç)
    $veri = Join-Path $dir "veri"
    $null = robocopy (Join-Path $Root "data") $veri /MIR /XD hf_cache logs raw eval_chroma /XF crawl.lock /R:1 /W:1 /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) { throw "Veriler kopyalanamadı (robocopy: $LASTEXITCODE)" }
    $global:LASTEXITCODE = 0
    return $dir
}

function Start-Surum($S) {
    $port = 8000 + $S.No
    $url = "http://localhost:$port"
    if (Test-Hazir $url) {
        Write-Host "$($S.Ad) zaten açık: $url" -ForegroundColor Green
        if (-not $Arka) { Start-Process $url }
        return $null
    }
    Stop-Surum $S.Ad | Out-Null
    $dir = Initialize-Surum $S
    Set-SurumOrtami (Join-Path $dir "veri")
    $log = Join-Path $dir "surum.log"
    $backend = Join-Path $dir "backend"
    Write-Host "$($S.Ad) başlatılıyor ($env:EMBEDDING_DEVICE; modeller yükleniyor, ~1 dakika)..."
    if ($Arka) {
        $cmd = "`"`"$Py`" `"$Sunucu`" --surum $($S.Ad) --port $port --kod `"$dir`" > `"$log`" 2>&1`""
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $cmd -WorkingDirectory $backend -WindowStyle Hidden
        $islem = $null
    } else {
        # Bu pencereye bağlı çalışır: pencere kapanınca eski sürüm de kapanır
        $islem = Start-Process -FilePath $Py -ArgumentList "`"$Sunucu`"", "--surum", $S.Ad, "--port", $port, "--kod", "`"$dir`"" `
            -WorkingDirectory $backend -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.hata"
    }
    $son = (Get-Date).AddMinutes(6)
    while (-not (Test-Hazir $url)) {
        if (($islem -and $islem.HasExited) -or (Get-Date) -gt $son) {
            throw "$($S.Ad) başlatılamadı. Günlük: $log"
        }
        Start-Sleep -Seconds 2
    }
    Write-Host "Hazır: $($S.Ad) -> $url   (güncel sürüm: $Guncel)" -ForegroundColor Green
    if (-not $Arka) { Start-Process $url }
    return $islem
}

if ($Temizle) {
    Stop-Surum "" | Out-Null
    if (Test-Path $SurumDir) {
        foreach ($d in Get-ChildItem $SurumDir -Directory) {
            $nm = Join-Path $d.FullName "frontend\node_modules"
            # Bağlantıyı (junction) hedefine dokunmadan kaldır; sonra klasörü sil
            if (Test-Path $nm) { cmd /c rmdir "$nm" | Out-Null }
            Invoke-Native { git -C $Root worktree remove --force $d.FullName | Out-Host } "$($d.Name) silinemedi"
        }
    }
    Invoke-Native { git -C $Root worktree prune } "git worktree prune başarısız"
    Write-Host "Eski sürüm klasörleri silindi." -ForegroundColor Green
    exit 0
}

if ($Durdur) {
    $n = Stop-Surum $Surum
    if ($n) { Write-Host "Kapatılan eski sürüm sayısı: $n" -ForegroundColor Green } else { Write-Host "Açık eski sürüm yok." }
    exit 0
}

$surumler = Get-Surumler
if (-not $surumler) { Write-Host "Sürüm etiketi bulunamadı (git tag)." -ForegroundColor Red; exit 1 }
$sonSurum = $surumler[-1]

if (-not $Surum) {
    Write-Host ""
    Write-Host "  AREL Asistan sürümleri" -ForegroundColor Cyan
    Write-Host ""
    foreach ($s in $surumler) {
        $durum = if ($s.Ad -eq $sonSurum.Ad) { "  <- güncel ($Guncel)" } elseif (Test-Hazir "http://localhost:$(8000 + $s.No)") { "  (açık: http://localhost:$(8000 + $s.No))" } else { "" }
        Write-Host ("  {0,2}) {1,-4} {2}{3}" -f $s.No, $s.Ad, $s.Baslik, $durum)
    }
    Write-Host "   K) Açık eski sürümleri kapat"
    Write-Host ""
    $secim = (Read-Host "Hangi sürüm açılsın? (ör. 1)").Trim()
    if ($secim -match '^[kK]$') {
        $n = Stop-Surum ""
        Write-Host "Kapatılan eski sürüm sayısı: $n"
        Start-Sleep -Seconds 2
        exit 0
    }
    $Surum = "v" + ($secim -replace '^[vV]', '')
}

$secilen = $surumler | Where-Object { $_.Ad -eq $Surum } | Select-Object -First 1
if (-not $secilen) { Write-Host "Böyle bir sürüm yok: $Surum" -ForegroundColor Red; if (-not $Arka) { Read-Host "Kapatmak için Enter" }; exit 1 }

if ($secilen.Ad -eq $sonSurum.Ad) {
    # En yeni sürüm zaten güncel uygulamanın kendisi
    & (Join-Path $PSScriptRoot "baslat.ps1") -Arka:$Arka
    exit $LASTEXITCODE
}

try {
    $islem = Start-Surum $secilen
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (-not $Arka) { Read-Host "Kapatmak için Enter" }
    exit 1
}
if ($islem) {
    Write-Host ""
    Write-Host "$($secilen.Ad) açık kaldığı sürece bu pencere açık kalmalı."
    Read-Host "Kapatmak için Enter'a basın (pencereyi kapatmak da kapatır)" | Out-Null
    Stop-Surum $secilen.Ad | Out-Null
}
