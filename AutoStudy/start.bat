@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "AUTOSTUDY_NODE=%~dp0..\.runtime\autostudy-node\node.exe"
if exist "%AUTOSTUDY_NODE%" goto node_found

for /f "delims=" %%I in ('where node 2^>nul') do (
  set "AUTOSTUDY_NODE=%%I"
  goto node_found
)
for %%P in (
  "%ProgramFiles%\nodejs\node.exe"
  "%ProgramFiles(x86)%\nodejs\node.exe"
  "%LOCALAPPDATA%\Programs\nodejs\node.exe"
) do (
  if exist %%~P (
    set "AUTOSTUDY_NODE=%%~P"
    goto node_found
  )
)

echo.
echo 未检测到 Node.js，请先安装 Node.js（LTS 版本）后再重新双击 Start-AutoStudy.bat。
echo 下载地址: https://nodejs.org/
echo 或在终端运行: winget install OpenJS.NodeJS.LTS
echo.
pause
exit /b 1

:node_found
if exist "node_modules\cheerio\package.json" goto deps_ready
echo 首次运行正在安装 Node.js 依赖（cheerio）...
for %%D in ("%AUTOSTUDY_NODE%") do set "NODE_DIR=%%~dpD"
set "AUTOSTUDY_NPM=%NODE_DIR%npm.cmd"
if exist "%AUTOSTUDY_NPM%" goto npm_found
for /f "delims=" %%N in ('where npm.cmd 2^>nul') do (
  set "AUTOSTUDY_NPM=%%N"
  goto npm_found
)

:npm_found
if not exist "%AUTOSTUDY_NPM%" (
  echo 未找到 npm，请确认已完整安装 Node.js 后重试。
  pause
  exit /b 1
)
set "PATH=%NODE_DIR%;%PATH%"
call "%AUTOSTUDY_NPM%" install --no-audit --no-fund
if errorlevel 1 (
  echo Node.js 依赖安装失败，请检查网络连接后重试。
  pause
  exit /b 1
)

:deps_ready
set "AUTOSTUDY_OPEN=--open"
if /i "%~1"=="--no-open" set "AUTOSTUDY_OPEN="
"%AUTOSTUDY_NODE%" server.js %AUTOSTUDY_OPEN%
if errorlevel 1 pause
