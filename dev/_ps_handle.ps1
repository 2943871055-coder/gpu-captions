$ErrorActionPreference = 'SilentlyContinue'

$all = @(Get-Process | Where-Object { $_.ProcessName -like 'python*' })
$sorted = $all | Sort-Object HandleCount -Descending
$target = [int]($sorted[0].Id)
"target pid = $target  (handles=$($sorted[0].HandleCount))"

"watching for 45s..."
for ($i = 0; $i -lt 10; $i++) {
    $p = Get-Process -Id $target -ErrorAction SilentlyContinue
    if ($null -eq $p) { "  process gone"; break }
    "  {0}  handles={1}  threads={2}  ws={3}MB" -f `
        ([DateTime]::Now.ToString('HH:mm:ss')), $p.HandleCount, $p.Threads.Count,
        [int]($p.WorkingSet64/1MB)
    Start-Sleep -Seconds 5
}
