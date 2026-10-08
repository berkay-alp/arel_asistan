<#
.SYNOPSIS
    Windows'a girişte AREL Asistan'ı arka planda otomatik başlatır ve masaüstüne kısayol koyar.
.PARAMETER Kaldir
    Otomatik başlatmayı ve kısayolları kaldırır.
#>
param([switch]$Kaldir)

$ErrorActionPreference = "Stop"
$TaskName = "AREL Asistan"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Baslat = Join-Path $PSScriptRoot "baslat.ps1"
$Durdur = Join-Path $PSScriptRoot "durdur.ps1"
$Desktop = [Environment]::GetFolderPath("Desktop")
$Shortcuts = @{
    "AREL Asistan.lnk" = @("-NoProfile -ExecutionPolicy Bypass -File `"$Baslat`"", "AREL Asistan'ı açar")
    "AREL Asistan'ı Durdur.lnk" = @("-NoProfile -ExecutionPolicy Bypass -File `"$Durdur`"", "AREL Asistan'ı durdurur")
    "AREL Asistan - Telefondan Erişim.lnk" = @("-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $PSScriptRoot 'telefon-erisimi.ps1')`"", "Aynı Wi-Fi'deki telefonlardan erişimi açar")
    "AREL Asistan - Sürümler.lnk" = @("-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $PSScriptRoot 'surumler.ps1')`"", "Eski sürümleri (v1, v2, ...) güncel sürümün yanında açar")
}

if ($Kaldir) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    foreach ($name in $Shortcuts.Keys) { Remove-Item (Join-Path $Desktop $name) -ErrorAction SilentlyContinue }
    Write-Host "Otomatik başlatma ve kısayollar kaldırıldı." -ForegroundColor Green
    exit 0
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Baslat`" -Arka" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "AREL Asistan'ı Windows'a girişte arka planda başlatır (zamanlanmış taramalar için)." -Force | Out-Null

$shell = New-Object -ComObject WScript.Shell
foreach ($name in $Shortcuts.Keys) {
    $lnk = $shell.CreateShortcut((Join-Path $Desktop $name))
    $lnk.TargetPath = "powershell.exe"
    $lnk.Arguments = $Shortcuts[$name][0]
    $lnk.Description = $Shortcuts[$name][1]
    $lnk.WorkingDirectory = $Root
    $lnk.Save()
}
Write-Host "Kuruldu: Windows'a her girişte AREL Asistan arka planda başlayacak." -ForegroundColor Green
Write-Host "Masaüstüne 'AREL Asistan', 'AREL Asistan'ı Durdur', 'AREL Asistan - Telefondan Erişim' ve 'AREL Asistan - Sürümler' kısayolları eklendi."
Write-Host "Kaldırmak için: .\scripts\windows\otomatik-baslat.ps1 -Kaldir"
