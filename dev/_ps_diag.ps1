$ErrorActionPreference = 'SilentlyContinue'

"=== python 进程（句柄/线程）==="
$rows = Get-Process | Where-Object { $_.ProcessName -like 'python*' }
if (-not $rows) {
    "(没有 python 进程)"
} else {
    $rows | Select-Object Id, ProcessName, HandleCount,
        @{n='Threads'; e={ $_.Threads.Count }},
        @{n='WS_MB';   e={ [int]($_.WorkingSet64/1MB) }} |
        Sort-Object HandleCount -Descending |
        Format-Table -AutoSize | Out-String -Width 200
}

"=== 全局：句柄前 8 ==="
Get-Process | Sort-Object HandleCount -Descending | Select-Object -First 8 `
    Id, ProcessName, HandleCount, @{n='Threads'; e={ $_.Threads.Count }} |
    Format-Table -AutoSize | Out-String -Width 200

"=== 全局：线程前 8 ==="
Get-Process | Sort-Object { $_.Threads.Count } -Descending | Select-Object -First 8 `
    Id, ProcessName, @{n='Threads'; e={ $_.Threads.Count }} |
    Format-Table -AutoSize | Out-String -Width 200

"=== GPU Engine 计数器实例数（任务管理器性能页要用）==="
$sw = [Diagnostics.Stopwatch]::StartNew()
$inst = (Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction SilentlyContinue).CounterSamples
$sw.Stop()
"实例数: " + $inst.Count + "   枚举耗时: " + $sw.ElapsedMilliseconds + " ms"

"=== 按进程分组（每个 pid 占多少实例）==="
$inst | ForEach-Object {
    if ($_.InstanceName -match 'pid_(\d+)_.*engtype_(\w+)') {
        [pscustomobject]@{ Pid = [int]$Matches[1]; Engine = $Matches[2] }
    }
} | Group-Object Pid | Sort-Object Count -Descending | Select-Object -First 10 `
        @{n='Pid'; e={ $_.Name }}, Count |
        Format-Table -AutoSize | Out-String -Width 200

"=== 其它耗时计数器 ==="
foreach ($c in '\Process(*)\% Processor Time', '\Process(*)\Handle Count', '\GPU Process Memory(*)\Dedicated Usage') {
    $sw2 = [Diagnostics.Stopwatch]::StartNew()
    $n = (Get-Counter $c -ErrorAction SilentlyContinue).CounterSamples.Count
    $sw2.Stop()
    "{0,-42} 实例 {1,5}   {2,5} ms" -f $c, $n, $sw2.ElapsedMilliseconds
}
