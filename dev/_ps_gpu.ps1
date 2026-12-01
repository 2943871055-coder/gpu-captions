$ErrorActionPreference = 'SilentlyContinue'

"=== 1. GPU Engine 实例爆炸的来源 ==="
$g = (Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction SilentlyContinue).CounterSamples
"总实例: " + $g.Count
"不同 pid: " + ($g | ForEach-Object {
    if ($_.InstanceName -match 'pid_(\d+)_') { $Matches[1] }
} | Sort-Object -Unique).Count
"不同 engtype: " + ($g | ForEach-Object {
    if ($_.InstanceName -match 'engtype_(\w+)') { $Matches[1] }
} | Sort-Object -Unique).Count

"每个 engtype 的实例数:"
$g | ForEach-Object {
    if ($_.InstanceName -match 'engtype_(\w+)') { $Matches[1] }
} | Group-Object | Sort-Object Count -Descending |
    Select-Object Name, Count | Format-Table -AutoSize | Out-String -Width 100

"=== 2. 列出占用 GPU 计数器实例最多的进程 ==="
$byPid = $g | ForEach-Object {
    if ($_.InstanceName -match 'pid_(\d+)_') { [int]$Matches[1] }
} | Group-Object | Sort-Object Count -Descending | Select-Object -First 12

foreach ($r in $byPid) {
    $p = Get-Process -Id ([int]$r.Name) -ErrorAction SilentlyContinue
    "{0,6}  inst={1,3}  {2}" -f $r.Name, $r.Count, $(if ($p) { $p.ProcessName } else { '(gone)' })
}

"=== 3. 任务管理器自身开销 ==="
$tm = Get-Process Taskmgr -ErrorAction SilentlyContinue
if ($tm) {
    $tm | Select-Object Id, HandleCount, @{n='Threads'; e={ $_.Threads.Count }},
        @{n='CPU'; e={ [math]::Round($_.CPU,1) }} | Format-Table -AutoSize | Out-String -Width 100
} else {
    "(任务管理器未运行)"
}

"=== 4. 总进程数 / 总线程数 ==="
$procs = @(Get-Process)
"进程数: " + $procs.Count
"总线程: " + ($procs | ForEach-Object { $_.Threads.Count } | Measure-Object -Sum).Sum
"总句柄: " + ($procs | Measure-Object HandleCount -Sum).Sum
