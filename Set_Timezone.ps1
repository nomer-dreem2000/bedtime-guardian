#Requires -Version 5.1
<#
Change the timezone used for the daily warning and shutdown times, then
restart the scheduler task so the new clock takes effect immediately.

Run it directly (it will prompt), or pass one value:
    .\Set_Timezone.ps1 UTC+05:30
    .\Set_Timezone.ps1 America/New_York
    .\Set_Timezone.ps1 UTC
    .\Set_Timezone.ps1 local
#>
[CmdletBinding()]
param(
    [string]$Timezone
)

$ErrorActionPreference = "Stop"
$taskName = "Bedtime Guardian"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath = Join-Path $projectDir "bedtime_guardian.py"

if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "Could not find bedtime_guardian.py next to this script."
}
$python = (Get-Command "python.exe" -ErrorAction Stop).Source

$configPath = Join-Path $env:LOCALAPPDATA "BedtimeGuardian\config.json"
$currentTimezone = "local"
if (Test-Path -LiteralPath $configPath) {
    try {
        $current = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
        if ($current.timezone) { $currentTimezone = [string]$current.timezone }
    } catch {
        # Keep the documented default if the config is unreadable.
    }
}

Write-Host ""
Write-Host "  Bedtime Guardian - set timezone" -ForegroundColor Cyan
Write-Host "  -------------------------------"
Write-Host "  Daily warning/shutdown times are interpreted in this timezone."
Write-Host "  Examples: local | UTC | UTC+05:30 | UTC-08:00 | Asia/Shanghai | America/New_York"

if ([string]::IsNullOrWhiteSpace($Timezone)) {
    $Timezone = Read-Host "Timezone [$currentTimezone]"
    if ([string]::IsNullOrWhiteSpace($Timezone)) {
        $Timezone = $currentTimezone
    }
}
$Timezone = $Timezone.Trim()

& $python $scriptPath --set-timezone $Timezone
if ($LASTEXITCODE -ne 0) {
    throw "The timezone was not saved. Check the examples above and try again."
}

$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Host ""
    Write-Host "Timezone saved, but the scheduled task is not installed." -ForegroundColor Yellow
    Write-Host "Run Install_Bedtime_Guardian.bat to install it."
    exit 0
}

Write-Host ""
Write-Host "Restarting the scheduled task with the new clock..."
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

$pidFile = Join-Path $env:LOCALAPPDATA "BedtimeGuardian\daemon.pid"
if (Test-Path -LiteralPath $pidFile) {
    try {
        $oldPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $oldPid" -ErrorAction SilentlyContinue
        if ($null -ne $process -and $process.CommandLine -match "bedtime_guardian\.py" -and $process.CommandLine -match "--run") {
            Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
        }
    } catch {
    }
}

Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 2
$task = Get-ScheduledTask -TaskName $taskName
if ($task.State -ne "Running") {
    throw "The timezone is saved, but the task did not restart (state: $($task.State)). Run Install_Bedtime_Guardian.bat."
}

Write-Host ""
Write-Host "Timezone updated and running: $Timezone" -ForegroundColor Green
Write-Host "Check the clock and next events with:"
Write-Host "  python `"$scriptPath`" --status"
Write-Host ""
