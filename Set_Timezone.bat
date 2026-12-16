@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Set_Timezone.ps1" %*
echo.
pause
endlocal
