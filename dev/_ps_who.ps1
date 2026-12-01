$ErrorActionPreference = 'SilentlyContinue'

"=== A. top cumulative CPU (since process start) ==="
Get-Process | Where-Object { $_.CPU -gt 0 } |
    Sort-Object CPU -Descending | Select-Object -First 12 `
        Id, ProcessName, @{n='CPU_s'; e={ [math]::Round($_.CPU,1) }},
        @{n='Threads'; e={ $_.Threads.Count }},
        @{n='Handles'; e={ $_.HandleCount }} |
    Format-Table -AutoSize | Out-String -Width 140

"=== B. real usage over 3s (delta sample) ==="
$s1 = @{}
foreach ($p in Get-Process) { $s1[$p.Id] = $p.CPU }
Start-Sleep -Seconds 3
"logical cores: " + [Environment]::ProcessorCount
$rows = @()
foreach ($p in Get-Process) {
    $prev = $s1[$p.Id]
    if ($null -ne $prev) {
        $d = $p.CPU - $prev
        if ($d -gt 0.03) {
            $rows += [pscustomobject]@{
                Pid  = $p.Id
                Name = $p.ProcessName
                Pct  = [math]::Round(100 * $d / 3, 1)
            }
        }
    }
}
$rows | Sort-Object Pct -Descending | Select-Object -First 12 |
    Format-Table -AutoSize | Out-String -Width 100

"=== C. memory pressure ==="
$os = Get-CimInstance Win32_OperatingSystem
"free MB: {0} / total MB: {1}" -f [int]($os.FreePhysicalMemory/1024), [int]($os.TotalVisibleMemorySize/1024)
