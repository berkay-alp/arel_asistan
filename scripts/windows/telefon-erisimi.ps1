<#
.SYNOPSIS
    AREL Asistan'ı aynı Wi-Fi'deki telefonlardan erişilebilir yapar (veya -Kapat ile kapatır).
.DESCRIPTION
    - .env dosyasında LAN_ACCESS=true yapar; uygulama 0.0.0.0 adresinde (yerel ağa açık) başlar.
    - Windows Güvenlik Duvarı'nda yalnızca 8000 numaralı TCP portuna gelen bağlantılara izin verir
      (bu adım yönetici onayı ister; açılan pencerede "Evet" deyin).
    - Uygulamayı yeniden başlatır ve telefondan açılacak adresi gösterir.
    Yönetim panelindeki "Telefondan erişim" kartında aynı adresin QR kodu görünür.
.PARAMETER Kapat
    Telefondan erişimi kapatır: güvenlik duvarı kuralını siler, LAN_ACCESS=false yapar.
#>
param([switch]$Kapat)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$EnvFile = Join-Path $Root ".env"
$RuleName = "AREL Asistan - telefon erisimi (8000)"

function Set-EnvValue([string]$Name, [string]$Value) {
    $lines = @()
    if (Test-Path $EnvFile) { $lines = @(Get-Content $EnvFile -Encoding UTF8) }
    $found = $false
    $lines = $lines | ForEach-Object {
        if ($_ -match "^\s*$Name\s*=") { $found = $true; "$Name=$Value" } else { $_ }
    }
    if (-not $found) { $lines += "$Name=$Value" }
    [System.IO.File]::WriteAllLines($EnvFile, [string[]]$lines, (New-Object System.Text.UTF8Encoding($false)))
}

# Güvenlik duvarı kuralı yönetici yetkisi ister: yalnızca bu adım yükseltilmiş PowerShell'de çalışır
if ($Kapat) {
    $firewall = "Remove-NetFirewallRule -DisplayName '$RuleName' -ErrorAction SilentlyContinue"
} else {
    $firewall = "Remove-NetFirewallRule -DisplayName '$RuleName' -ErrorAction SilentlyContinue; " +
        "New-NetFirewallRule -DisplayName '$RuleName' -Direction Inbound -Protocol TCP -LocalPort 8000 " +
        "-Action Allow -Profile Private,Public,Domain | Out-Null"
}
Write-Host "Güvenlik duvarı ayarı için yönetici onayı isteniyor (açılan pencerede 'Evet' deyin)..."
try {
    $proc = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden `
        -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $firewall
    if ($proc.ExitCode -ne 0) { throw "Güvenlik duvarı komutu başarısız oldu (çıkış kodu $($proc.ExitCode))." }
} catch {
    Write-Host "Yönetici onayı verilmedi veya güvenlik duvarı ayarlanamadı: $($_.Exception.Message)" -ForegroundColor Red
    Read-Host "Kapatmak için Enter"
    exit 1
}

if ($Kapat) { Set-EnvValue "LAN_ACCESS" "false" } else { Set-EnvValue "LAN_ACCESS" "true" }

& (Join-Path $PSScriptRoot "durdur.ps1") | Out-Null
Start-Sleep -Seconds 2
& (Join-Path $PSScriptRoot "baslat.ps1") -Arka

if ($Kapat) {
    Write-Host "Telefondan erişim kapatıldı; uygulama yalnızca bu bilgisayardan açılabilir." -ForegroundColor Green
} else {
    $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' -and $_.PrefixOrigin -ne 'WellKnown' } |
        Select-Object -ExpandProperty IPAddress
    Write-Host ""
    Write-Host "Telefondan erişim açık. Aynı Wi-Fi'deki telefondan şu adreslerden birini açın:" -ForegroundColor Green
    foreach ($ip in $ips) { Write-Host "    http://${ip}:8000" -ForegroundColor Cyan }
    Write-Host "QR kodu: Yönetim paneli -> 'Telefondan erişim' kartı."
    Write-Host "Not: Wi-Fi ağı istemcilerin birbirini görmesini engelliyorsa (bazı kampüs ağları) telefondan bağlanılamaz;"
    Write-Host "     bu durumda telefonun mobil erişim noktasına (hotspot) bağlanmak işe yarar."
}
Read-Host "Kapatmak için Enter"
