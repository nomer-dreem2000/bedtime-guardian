#Requires -Version 5.1
<#
Registers Bedtime Guardian to start automatically when this Windows user logs
on, then starts it now. No administrator password is needed; the task runs
with the current user's normal, non-elevated token.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$taskName = "Bedtime Guardian"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath = Join-Path $projectDir "bedtime_guardian.py"
$fidgetPath = Join-Path $projectDir "fidget_card.py"

function Stop-OurDaemon {
    # The scheduled task process is normally stopped by Stop-ScheduledTask.
    # Also cover a scheduler started by hand via the PID file, checking the
    # command line first so an unrelated process that reused the PID is safe.
    $pidFile = Join-Path $env:LOCALAPPDATA "BedtimeGuardian\daemon.pid"
    if (-not (Test-Path -LiteralPath $pidFile)) { return }
    try {
        $oldPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $oldPid" -ErrorAction SilentlyContinue
        if ($null -ne $process -and $process.CommandLine -match "bedtime_guardian\.py" -and $process.CommandLine -match "--run") {
            Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped the previous Bedtime Guardian process (PID $oldPid)."
        }
    } catch {
        # Stopping the scheduled task below is the primary method. A stale or
        # unreadable PID file must not block reinstall.
    }
}

Write-Host ""
Write-Host "  Bedtime Guardian setup" -ForegroundColor Cyan
Write-Host "  ----------------------"

if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "Could not find bedtime_guardian.py next to this installer. Keep the whole bedtime_guardian folder together."
}
if (-not (Test-Path -LiteralPath $fidgetPath -PathType Leaf)) {
    throw "Could not find fidget_card.py next to this installer. Keep the whole bedtime_guardian folder together."
}

$pythonCommand = Get-Command "python.exe" -ErrorAction SilentlyContinue
if ($null -eq $pythonCommand) {
    throw "Python 3 was not found on PATH. Install Python, then run this installer again."
}
$python = $pythonCommand.Source
$pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    $pythonw = $python
}

& $python -c "from PIL import Image, ImageTk; from zoneinfo import ZoneInfo; ZoneInfo('America/New_York')" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing the Pillow and timezone dependencies..."
    & $python -m pip install --disable-pip-version-check --quiet -r (Join-Path $projectDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "Could not install dependencies. Run: `"$python`" -m pip install -r `"$projectDir\requirements.txt`""
    }
}

& $python $scriptPath --version
if ($LASTEXITCODE -ne 0) {
    throw "Bedtime Guardian could not be started with $python."
}

$userId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($null -ne $existingTask) {
    Write-Host "Replacing the existing scheduled task..."
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Stop-OurDaemon
}

$arguments = '"{0}" --run' -f $scriptPath
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $projectDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew

$description = "Shows an interactive fidget-card warning at 9:55 PM and automatically shuts down Windows at 10:00 PM every day (local time)."
Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description $description `
    -Force | Out-Null

Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 3

$task = Get-ScheduledTask -TaskName $taskName
$info = Get-ScheduledTaskInfo -TaskName $taskName
if ($task.State -ne "Running") {
    throw "The task was registered but did not enter the Running state (current state: $($task.State), last result: $($info.LastTaskResult)). Check $env:LOCALAPPDATA\BedtimeGuardian\bedtime_guardian.log."
}

Write-Host ""
Write-Host "  Installed and running." -ForegroundColor Green
Write-Host "  Daily warning:   9:55 PM (on-screen card + Windows notification)"
Write-Host "  Daily shutdown:  10:00 PM (automatic; save your work when warned)"
Write-Host "  Starts by itself when $userId signs in."
Write-Host "  Task name:       $taskName"
Write-Host "  Logs:            $env:LOCALAPPDATA\BedtimeGuardian\bedtime_guardian.log"
Write-Host ""
Write-Host "  Preview the warning without shutting down:"
Write-Host "    powershell -ExecutionPolicy Bypass -File `"$projectDir\Test_Notification.ps1`""
Write-Host "  Check status:"
Write-Host "    python `"$scriptPath`" --status"
Write-Host ""
