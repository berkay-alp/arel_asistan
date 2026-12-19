<#
.SYNOPSIS
    AREL Asistan'ı ilk kez kurar ve başlatır (Windows, Docker gerekmez).
.DESCRIPTION
    1. Python 3.11/3.12 arar; yoksa winget ile Python 3.11'i kullanıcı hesabına kurar.
    2. .venv sanal ortamını oluşturur, PyTorch (CPU) ve gerekli kütüphaneleri yükler.
    3. Yapay zekâ modellerini (~4,5 GB) data\hf_cache klasörüne indirir.
    4. Uygulamayı başlatır ve tarayıcıda açar (scripts\windows\baslat.ps1).
    Kurulum tamamlandıysa tekrar çalıştırıldığında bu adımları atlar ve yalnızca uygulamayı açar.
.PARAMETER Baslatma
    Kurulumdan sonra uygulamayı başlatma (test için).
#>
param([switch]$Baslatma)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Venv = Join-Path $Root ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Marker = Join-Path $Venv "kurulum-tamam.txt"
$env:PYTHONUTF8 = "1"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"

function Write-Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Stop-Setup($text) {
    Write-Host ""; Write-Host "HATA: $text" -ForegroundColor Red
    Read-Host "Kapatmak için Enter"; exit 1
}
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { Stop-Setup "$What başarısız oldu (çıkış kodu $LASTEXITCODE). İnternet bağlantısını kontrol edip KURULUM.cmd'yi yeniden çalıştırın." }
}
function Test-PythonOk([string]$Exe, [string[]]$Pre = @()) {
    try {
        $v = & $Exe @Pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        return ($LASTEXITCODE -eq 0 -and ($v -eq "3.11" -or $v -eq "3.12"))
    } catch { return $false }
}
function Find-Python {
    foreach ($ver in "3.11", "3.12") {
        if ((Get-Command py -ErrorAction SilentlyContinue) -and (Test-PythonOk "py" @("-$ver"))) {
            return (& py "-$ver" -c "import sys; print(sys.executable)").Trim()
        }
    }
    $cands = @()
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $cands += $cmd.Source }
    $cands += "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
              "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
              "$env:ProgramFiles\Python311\python.exe", "$env:ProgramFiles\Python312\python.exe"
    foreach ($c in $cands) { if ((Test-Path $c) -and (Test-PythonOk $c)) { return $c } }
    return $null
}

Write-Host "AREL Asistan kurulumu" -ForegroundColor Green
Write-Host "Klasör: $Root"

if (-not (Test-Path $Marker)) {
    # Windows'un 260 karakterlik yol sınırı: PyTorch ve model dosyalarının yolları ~155 karakter tutuyor
    $longPaths = (Get-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -ErrorAction SilentlyContinue).LongPathsEnabled -eq 1
    if (-not $longPaths -and $Root.Length -gt 90) {
        Stop-Setup ("Klasör yolu Windows için fazla uzun ($($Root.Length) karakter): $Root`n" +
            "'arel-asistan' klasörünü C:\arel-asistan gibi kısa bir yere taşıyıp KURULUM.cmd'yi oradan çalıştırın.")
    }
    Write-Host "İlk kurulum internet hızına göre 15-30 dakika sürer (yaklaşık 6 GB indirilir). Pencereyi kapatmayın."

    # 1) Python
    Write-Step "1/4 Python kontrol ediliyor"
    if (-not (Test-Path $Py)) {
        $sysPy = Find-Python
        if (-not $sysPy) {
            if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
                Stop-Setup "Python 3.11 bulunamadı. https://www.python.org/downloads/release/python-3119/ adresinden kurup KURULUM.cmd'yi yeniden çalıştırın."
            }
            Write-Host "Python 3.11 bulunamadı; winget ile kuruluyor..."
            & winget install -e --id Python.Python.3.11 --scope user --silent --accept-package-agreements --accept-source-agreements
            $sysPy = Find-Python
            if (-not $sysPy) { Stop-Setup "Python kurulamadı. https://www.python.org/downloads/release/python-3119/ adresinden kurup KURULUM.cmd'yi yeniden çalıştırın." }
        }
        Write-Host "Kullanılan Python: $sysPy"
        Invoke-Checked $sysPy @("-m", "venv", $Venv) "Sanal ortam oluşturma"
    } else {
        Write-Host "Sanal ortam zaten var: $Venv"
    }

    # 2) Kütüphaneler
    Write-Step "2/4 Kütüphaneler yükleniyor (en uzun adım)"
    Invoke-Checked $Py @("-m", "pip", "install", "--upgrade", "pip") "pip güncelleme"
    Invoke-Checked $Py @("-m", "pip", "install", "--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.11.0") "PyTorch kurulumu"
    Invoke-Checked $Py @("-m", "pip", "install", "-r", (Join-Path $Root "backend\requirements.txt")) "Kütüphane kurulumu"

    # 3) Ayar dosyası
    Write-Step "3/4 Ayarlar kontrol ediliyor"
    $envFile = Join-Path $Root ".env"
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $Root ".env.example") $envFile
        Write-Host ".env oluşturuldu; Gemini için GOOGLE_API_KEY değerini .env dosyasına girin." -ForegroundColor Yellow
    } else {
        Write-Host ".env hazır."
    }

    # 4) Modeller
    Write-Step "4/4 Yapay zekâ modelleri indiriliyor (~4,5 GB, bir kez)"
    Push-Location (Join-Path $Root "backend")
    try { Invoke-Checked $Py @("-m", "app.cli", "download-models") "Model indirme" } finally { Pop-Location }

    Set-Content -Path $Marker -Value (Get-Date -Format s) -Encoding ascii
    Write-Host ""; Write-Host "Kurulum tamamlandı." -ForegroundColor Green
} else {
    Write-Host "Kurulum daha önce tamamlanmış; uygulama açılıyor."
}

if (-not $Baslatma) {
    Write-Host ""
    Write-Host "Uygulama başlatılıyor; tarayıcıda http://localhost:8000 açılacak."
    Write-Host "Yönetim paneli girişi: .env dosyasındaki ADMIN_USERNAME ve ADMIN_PASSWORD değerleri."
    & (Join-Path $PSScriptRoot "baslat.ps1")
}
