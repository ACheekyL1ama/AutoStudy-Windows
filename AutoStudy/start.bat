@echo off
setlocal
cd /d "%~dp0"
set "AUTOSTUDY_NODE=%~dp0..\.runtime\autostudy-node\node.exe"
if exist "%AUTOSTUDY_NODE%" goto node_found

for /f "delims=" %%I in ('where node 2^>nul') do (
  set "AUTOSTUDY_NODE=%%I"
  goto node_found
)
if exist "%ProgramFiles%\nodejs\node.exe" (
  set "AUTOSTUDY_NODE=%ProgramFiles%\nodejs\node.exe"
  goto node_found
)
if exist "%ProgramFiles(x86)%\nodejs\node.exe" (
  set "AUTOSTUDY_NODE=%ProgramFiles(x86)%\nodejs\node.exe"
  goto node_found
)
if exist "%LOCALAPPDATA%\Programs\nodejs\node.exe" (
  set "AUTOSTUDY_NODE=%LOCALAPPDATA%\Programs\nodejs\node.exe"
  goto node_found
)

echo.
echo Node.js not found. Please install Node.js LTS from https://nodejs.org/
echo Or run in terminal: winget install OpenJS.NodeJS.LTS
echo Then run Start-AutoStudy.bat again.
echo.
pause
exit /b 1

:node_found
if exist "node_modules\cheerio\package.json" goto deps_ready
echo Installing Node.js dependencies (cheerio)...
for %%D in ("%AUTOSTUDY_NODE%") do set "NODE_DIR=%%~dpD"
set "AUTOSTUDY_NPM=%NODE_DIR%npm.cmd"
if exist "%AUTOSTUDY_NPM%" goto npm_found
for /f "delims=" %%N in ('where npm.cmd 2^>nul') do (
  set "AUTOSTUDY_NPM=%%N"
  goto npm_found
)

:npm_found
if not exist "%AUTOSTUDY_NPM%" (
  echo npm.cmd not found. Please reinstall Node.js LTS from https://nodejs.org/
  pause
  exit /b 1
)
set "PATH=%NODE_DIR%;%PATH%"
call "%AUTOSTUDY_NPM%" install --no-audit --no-fund
if errorlevel 1 (
  echo Failed to install Node.js dependencies. Check your network and retry.
  pause
  exit /b 1
)

:deps_ready
set "AUTOSTUDY_OPEN=--open"
if /i "%~1"=="--no-open" set "AUTOSTUDY_OPEN="
"%AUTOSTUDY_NODE%" server.js %AUTOSTUDY_OPEN%
if errorlevel 1 pause
