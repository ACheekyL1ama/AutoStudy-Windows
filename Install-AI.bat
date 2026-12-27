@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
echo Starting local AI setup...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup-AutoStudy.ps1" -PythonOnly
if errorlevel 1 goto failed
"%~dp0.venv\Scripts\python.exe" -u "%~dp0setup_local_ai.py"
if errorlevel 1 goto failed
if /i not "%~1"=="--no-pause" pause
exit /b 0

:failed
echo Local AI setup did not finish. See the message above.
if /i not "%~1"=="--no-pause" pause
exit /b 1
