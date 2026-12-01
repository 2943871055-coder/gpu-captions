$ErrorActionPreference = 'SilentlyContinue'

function Measure-Counters($tag) {
    "===== $tag ====="
    foreach ($c in '\GPU Engine(*)\Utilization Percentage',
                   '\Process(*)\% Processor Time',
                   '\Process(*)\Handle Count',
                   '\Process(*)\Thread Count') {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $s = (Get-Counter $c -ErrorAction SilentlyContinue).CounterSamples
        $sw.Stop()
        "{0,-42} inst {1,5}  {2,6} ms" -f $c, $s.Count, $sw.ElapsedMilliseconds
    }
    $g = (Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction SilentlyContinue).CounterSamples
    $pids = $g | ForEach-Object {
        if ($_.InstanceName -match 'pid_(\d+)_') { [int]$Matches[1] }
    } | Sort-Object -Unique
    "distinct processes with GPU counters: " + $pids.Count
    "python processes: " + (@(Get-Process | Where-Object { $_.ProcessName -like 'python*' }).Count)
    ""
}

Measure-Counters "BASELINE (app not running)"

"starting app..."
Start-Process pythonw -ArgumentList 'D:\apps\GPUCaptions\runner.py' `
    -WorkingDirectory 'D:\apps\GPUCaptions'
Start-Sleep 18

Measure-Counters "APP RUNNING"

"=== python process detail ==="
Get-Process | Where-Object { $_.ProcessName -like 'python*' } |
    Select-Object Id, ProcessName, HandleCount,
        @{n='Threads'; e={ $_.Threads.Count }},
        @{n='WS_MB'; e={ [int]($_.WorkingSet64/1MB) }} |
    Format-Table -AutoSize | Out-String -Width 200
