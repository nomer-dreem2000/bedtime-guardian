#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$PurgeData
)

$ErrorActionPreference = "Stop"
$taskName = "Bedtime Guardian"
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "  Bedtime Guardian removal" -ForegroundColor Cyan
Write-Host "  ------------------------"

if ($null -ne $task) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "Removed the scheduled task; it will no longer start at sign-in."
} else {
    Write-Host "The Bedtime Guardian scheduled task was not found."
}

$pidFile = Join-Path $env:LOCALAPPDATA "BedtimeGuardian\daemon.pid"
if (Test-Path -LiteralPath $pidFile) {
    try {
        $oldPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $oldPid" -ErrorAction SilentlyContinue
        if ($null -ne $process -and $process.CommandLine -match "bedtime_guardian\.py" -and $process.CommandLine -match "--run") {
            Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped the running Bedtime Guardian process (PID $oldPid)."
        }
    } catch {
        Write-Host "The PID file was stale; no extra process was stopped."
    }
}

if ($PurgeData) {
    $dataDir = Join-Path $env:LOCALAPPDATA "BedtimeGuardian"
    $resolvedLocal = [System.IO.Path]::GetFullPath($env:LOCALAPPDATA).TrimEnd("\")
    $resolvedData = [System.IO.Path]::GetFullPath($dataDir).TrimEnd("\")
    if ($resolvedData -eq ($resolvedLocal + "\BedtimeGuardian") -and (Test-Path -LiteralPath $resolvedData)) {
        Remove-Item -LiteralPath $resolvedData -Recurse -Force
        Write-Host "Removed logs and daily state from $resolvedData."
    }
} else {
    Write-Host "Logs and daily state were kept in $env:LOCALAPPDATA\BedtimeGuardian."
    Write-Host "Run uninstall.ps1 -PurgeData to remove them too."
}

Write-Host ""
Write-Host "Bedtime Guardian is uninstalled. No warning or automatic shutdown remains." -ForegroundColor Green
Write-Host ""
