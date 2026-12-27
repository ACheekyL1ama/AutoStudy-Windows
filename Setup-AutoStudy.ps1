param([switch]$PythonOnly)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$runtime = Join-Path $PSScriptRoot '.runtime\cpython-3.12.16-windows-x86_64-none'
$bundledPython = Join-Path $runtime 'python.exe'
$venv = Join-Path $PSScriptRoot '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$config = Join-Path $venv 'pyvenv.cfg'
$wheels = Join-Path $PSScriptRoot 'wheels'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PSScriptRoot '.runtime\playwright'

function Find-SystemPython {
    foreach ($candidate in @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python'; Args = @() },
        @{ Exe = 'python3'; Args = @() }
    )) {
        $cmd = Get-Command $candidate.Exe -ErrorAction SilentlyContinue
        if (!$cmd) { continue }
        try {
            $ver = & $cmd.Source @($candidate.Args + @('-c', 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}"); raise SystemExit(0 if sys.version_info >= (3, 10) else 1)')) 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver) {
                return @{ Exe = $cmd.Source; Args = $candidate.Args }
            }
        } catch {
            continue
        }
    }
    return $null
}

$useBundled = Test-Path -LiteralPath $bundledPython
$needVenv = !(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $config)
if (!$needVenv -and $useBundled) {
    $needVenv = !(Get-Content -LiteralPath $config | Where-Object { $_ -eq "home = $runtime" })
}

if ($needVenv) {
    Write-Host 'Preparing Python environment...'
    if ($useBundled) {
        & $bundledPython -m venv $venv
    } else {
        $sysPy = Find-SystemPython
        if (!$sysPy) {
            Write-Host ''
            Write-Host '未检测到 Python 3.10 及以上版本。' -ForegroundColor Red
            Write-Host '请先安装 Python 3.12（安装时务必勾选 "Add python.exe to PATH"）：'
            Write-Host '  下载地址: https://www.python.org/downloads/'
            Write-Host '  或打开终端运行: winget install Python.Python.3.12'
            Write-Host ''
            throw 'Python 3.10+ is required.'
        }
        & $sysPy.Exe @($sysPy.Args + @('-m', 'venv', $venv))
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}

$hasWheels = (Test-Path -LiteralPath $wheels) -and ((Get-ChildItem -LiteralPath $wheels -Filter '*.whl' -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)
if ($hasWheels) {
    & $python -m pip --isolated --disable-pip-version-check install --quiet --no-index --find-links .\wheels -r requirements-autostudy.txt
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the bundled Python dependencies.' }
} else {
    & $python -c 'import bs4, playwright, requests' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host '首次运行正在在线安装 Python 依赖（beautifulsoup4、playwright、requests）...'
        & $python -m pip --disable-pip-version-check install -r requirements-autostudy.txt
        if ($LASTEXITCODE -ne 0) {
            Write-Host '正在使用兼容版本重试安装 Python 依赖...'
            & $python -m pip --disable-pip-version-check install beautifulsoup4 playwright requests
            if ($LASTEXITCODE -ne 0) { throw 'Could not install Python dependencies. Check your network and retry.' }
        }
    }
}

if ($PythonOnly) { return }

& $python -c 'from AutoStudy.browser_player import installed_browser; raise SystemExit(0 if installed_browser() else 2)'
if ($LASTEXITCODE -eq 0) { return }
if ($LASTEXITCODE -ne 2) { throw 'Could not detect Chrome or Edge.' }

& $python -c 'from pathlib import Path; from playwright.sync_api import sync_playwright; p = sync_playwright().start(); exists = Path(p.chromium.executable_path).is_file(); p.stop(); raise SystemExit(0 if exists else 2)'
if ($LASTEXITCODE -eq 2) {
    Write-Host 'Downloading Chromium. This is required on the first run.'
    & $python -m playwright install chromium --no-shell
    if ($LASTEXITCODE -ne 0) { throw 'Could not download Chromium. Check your connection and retry.' }
} elseif ($LASTEXITCODE -ne 0) {
    throw 'Could not locate Chromium.'
}
