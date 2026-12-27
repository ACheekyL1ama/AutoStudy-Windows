@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PLAYWRIGHT_BROWSERS_PATH=%~dp0.runtime\playwright"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-AutoStudy.ps1"
if errorlevel 1 goto failed
if /i "%~1"=="--setup-only" exit /b 0
call "%~dp0AutoStudy\start.bat" %*
exit /b %errorlevel%

:failed
echo Setup failed. Check the message above and run Start-AutoStudy.bat again.
if /i not "%~1"=="--setup-only" pause
exit /b 1
