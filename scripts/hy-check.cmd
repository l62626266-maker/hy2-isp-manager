@echo off
setlocal
set "POWERSHELL_TELEMETRY_OPTOUT=1"
set "POWERSHELL_UPDATECHECK=Off"
set "PSModuleAnalysisCachePath=NUL"
where pwsh.exe >nul 2>&1
if errorlevel 1 (
  echo PowerShell 7.4 or newer is required. https://aka.ms/powershell
  pause
  exit /b 1
)
pwsh.exe -NoLogo -NoProfile -File "%~dp0hy-check.ps1"
set "result=%errorlevel%"
pause
exit /b %result%
