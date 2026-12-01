$ErrorActionPreference = 'SilentlyContinue'

"=== python 进程 ==="
$rows = Get-Process | Where-Object { $_.ProcessName -like 'python*' }
if (-not $rows) {
    "(没有 python 进程在跑)"
} else {
    $rows | Select-Object Id, ProcessName, HandleCount,
        @{n='Threads'; e={ $_.Threads.Count }},
        @{n='WS_MB'; e={ [int]($_.WorkingSet64/1MB) }},
        @{n='CPU_s'; e={ [math]::Round($_.CPU,1) }} |
        Sort-Object HandleCount -Descending | Format-Table -AutoSize | Out-String -Width 200
}

"=== 句柄最多的前 10 个进程 ==="
Get-Process | Sort-Object HandleCount -Descending | Select-Object -First 10 `
    Id, ProcessName, HandleCount, @{n='Threads'; e={ $_.Threads.Count }} |
    Format-Table -AutoSize | Out-String -Width 200

"=== 线程最多的前 10 个进程 ==="
Get-Process | Sort-Object { $_.Threads.Count } -Descending | Select-Object -First 10 `
    Id, ProcessName, @{n='Threads'; e={ $_.Threads.Count }}, HandleCount |
    Format-Table -AutoSize | Out-String -Width 200

"=== 系统概况 ==="
"进程总数: " + (Get-Process).Count
$os = Get-CimInstance Win32_OperatingSystem
"可用内存MB: " + [int]($os.FreePhysicalMemory/1024)
