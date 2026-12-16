#Requires -Version 5.1
# Shows the warning card without scheduling a shutdown.
# With -StayOpen, launches an interactive preview that stays open until closed.
param(
    [switch]$StayOpen
)
$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath = Join-Path $projectDir "bedtime_guardian.py"
$python = (Get-Command "python.exe" -ErrorAction Stop).Source

if ($StayOpen) {
    $pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
    if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
        $pythonw = $python
    }
    Start-Process -FilePath $pythonw -ArgumentList @("`"$scriptPath`"", "--launch-preview") -WorkingDirectory $projectDir | Out-Null
    Write-Host "Bedtime Guardian fidget preview launched. Use Close or Escape to dismiss it."
} else {
    & $python $scriptPath --test-notification
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
