#Requires -Version 5.1
<#
Change the daily warning and automatic shutdown times, then restart the
scheduler task so the new timing takes effect immediately.

Run it directly (it will prompt), or pass two 24-hour times:
    .\Set_Schedule.ps1 21:30 22:15
#>
[CmdletBinding()]
param(
    [string]$WarningTime,
    [string]$ShutdownTime
)

$ErrorActionPreference = "Stop"
$taskName = "Bedtime Guardian"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath = Join-Path $projectDir "bedtime_guardian.py"

function ConvertTo-ScheduleTime {
    param([string]$Value)
    foreach ($format in @("HH:mm", "H:mm")) {
        $parsed = [datetime]::MinValue
        if ([datetime]::TryParseExact(
                $Value.Trim(),
                $format,
                [System.Globalization.CultureInfo]::InvariantCulture,
                [System.Globalization.DateTimeStyles]::None,
                [ref]$parsed)) {
            return $parsed.ToString("HH:mm")
        }
    }
    return $null
}

function Read-ScheduleTime {
    param([string]$Prompt, [string]$Default)
    while ($true) {
        $answer = Read-Host "$Prompt [$Default]"
        if ([string]::IsNullOrWhiteSpace($answer)) {
            return $Default
        }
        $normalized = ConvertTo-ScheduleTime $answer
        if ($null -ne $normalized) {
            return $normalized
        }
        Write-Host "Please enter a 24-hour time such as 21:30 or 22:15." -ForegroundColor Yellow
    }
}

if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "Could not find bedtime_guardian.py next to this script."
}
$python = (Get-Command "python.exe" -ErrorAction Stop).Source

$configPath = Join-Path $env:LOCALAPPDATA "BedtimeGuardian\config.json"
$currentWarning = "21:55"
$currentShutdown = "22:00"
if (Test-Path -LiteralPath $configPath) {
    try {
        $current = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
        if ($current.warning_time) { $currentWarning = [string]$current.warning_time }
        if ($current.shutdown_time) { $currentShutdown = [string]$current.shutdown_time }
    } catch {
        # Fall back to the documented defaults if the file is unreadable.
    }
}

Write-Host ""
Write-Host "  Bedtime Guardian - change daily times" -ForegroundColor Cyan
Write-Host "  ------------------------------------"
Write-Host "  Times use the 24-hour clock in this computer's local time."

if ([string]::IsNullOrWhiteSpace($WarningTime)) {
    $WarningTime = Read-ScheduleTime "Warning time (HH:MM)" $currentWarning
} else {
    $WarningTime = ConvertTo-ScheduleTime $WarningTime
    if ($null -eq $WarningTime) { throw "Invalid warning time. Use HH:MM such as 21:30." }
}
if ([string]::IsNullOrWhiteSpace($ShutdownTime)) {
    $ShutdownTime = Read-ScheduleTime "Automatic shutdown time (HH:MM)" $currentShutdown
} else {
    $ShutdownTime = ConvertTo-ScheduleTime $ShutdownTime
    if ($null -eq $ShutdownTime) { throw "Invalid shutdown time. Use HH:MM such as 22:00." }
}

& $python $scriptPath --set-schedule $WarningTime $ShutdownTime
if ($LASTEXITCODE -ne 0) {
    throw "The new times were not saved. The warning must be earlier than the shutdown time."
}

$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Host ""
    Write-Host "Times saved, but the scheduled task is not installed." -ForegroundColor Yellow
    Write-Host "Run Install_Bedtime_Guardian.bat to install it."
    exit 0
}

Write-Host ""
Write-Host "Restarting the scheduled task..."
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

# In case a manual --run instance holds the single-instance mutex, stop only
# the process named by our own PID file and only if its command line matches.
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
    throw "The new times are saved, but the task did not restart (state: $($task.State)). Run Install_Bedtime_Guardian.bat."
}

Write-Host ""
Write-Host "Schedule updated and running." -ForegroundColor Green
Write-Host "  Daily warning:  $WarningTime"
Write-Host "  Daily shutdown: $ShutdownTime (automatic)"
Write-Host ""
