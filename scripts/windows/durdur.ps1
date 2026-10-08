<#

.SYNOPSIS

    Arka planda çalışan AREL Asistan'ı durdurur.

#>

$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |

    Where-Object { $_.CommandLine -like "*uvicorn app.main:app*--port 8000*" }

if (-not $procs) {

    Write-Host "AREL Asistan çalışmıyor."

} else {

    foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }

    Write-Host "AREL Asistan durduruldu." -ForegroundColor Green

}

