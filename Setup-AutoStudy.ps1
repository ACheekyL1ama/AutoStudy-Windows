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

function Invoke-Quiet {
    param([string]$Exe, [string[]]$Arguments = @())
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $global:LASTEXITCODE = 0
        $out = & $Exe @Arguments 2>&1
        return @{ Code = $LASTEXITCODE; Output = $out }
    } catch {
        return @{ Code = 1; Output = @() }
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Invoke-Live {
    param([string]$Exe, [string[]]$Arguments = @())
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $global:LASTEXITCODE = 0
        & $Exe @Arguments | Out-Host
        return [int]$LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Test-PythonCandidate {
    param([string]$Exe, [string[]]$Prefix = @())
    if (!$Exe -or !(Test-Path -LiteralPath $Exe)) { return $null }
    # Skip Windows Store app execution alias stub
    if ($Exe -like '*\WindowsApps\python*.exe') { return $null }
    # No double quotes inside -c string (Windows PowerShell 5.1 strips them)
    $code = 'import sys; print(sys.version_info[0], sys.version_info[1]); raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'
    $res = Invoke-Quiet -Exe $Exe -Arguments ($Prefix + @('-c', $code))
    if ($res.Code -eq 0 -and $res.Output) {
        $first = ($res.Output | Where-Object { $_ -is [string] } | Select-Object -First 1)
        if ($first) {
            return @{ Exe = $Exe; Prefix = $Prefix; Version = ($first.Trim() -replace '\s+', '.') }
        }
    }
    return $null
}

function Find-SystemPython {
    # 1. Try commands on PATH (py -3, python, python3)
    foreach ($candidate in @(
        @{ Exe = 'py'; Prefix = @('-3') },
        @{ Exe = 'python'; Prefix = @() },
        @{ Exe = 'python3'; Prefix = @() }
    )) {
        $cmd = Get-Command $candidate.Exe -ErrorAction SilentlyContinue
        if (!$cmd) { continue }
        $hit = Test-PythonCandidate -Exe $cmd.Source -Prefix $candidate.Prefix
        if ($hit) { return $hit }
    }

    # 2. Scan Windows Registry (even if user forgot to check "Add python.exe to PATH")
    $regPaths = @()
    foreach ($root in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore', 'HKLM:\Software\WOW6432Node\Python\PythonCore')) {
        if (!(Test-Path -LiteralPath $root)) { continue }
        Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue | Sort-Object Name -Descending | ForEach-Object {
            $installKey = Join-Path $_.PSPath 'InstallPath'
            if (Test-Path -LiteralPath $installKey) {
                $props = Get-ItemProperty -LiteralPath $installKey -ErrorAction SilentlyContinue
                if ($props.ExecutablePath) { $regPaths += $props.ExecutablePath }
                elseif ($props.'(default)') { $regPaths += (Join-Path $props.'(default)' 'python.exe') }
            }
        }
    }
    foreach ($exe in ($regPaths | Select-Object -Unique)) {
        $hit = Test-PythonCandidate -Exe $exe
        if ($hit) { return $hit }
    }

    # 3. Scan standard Windows install directories
    $dirGlobs = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'),
        (Join-Path $env:ProgramFiles 'Python3*\python.exe'),
        'C:\Python3*\python.exe'
    )
    foreach ($glob in $dirGlobs) {
        $items = Get-Item -Path $glob -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
        foreach ($item in $items) {
            $hit = Test-PythonCandidate -Exe $item.FullName
            if ($hit) { return $hit }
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
        $code = Invoke-Live -Exe $bundledPython -Arguments @('-m', 'venv', $venv)
    } else {
        $sysPy = Find-SystemPython
        if (!$sysPy) {
            Write-Host ''
            Write-Host '未检测到 Python 3.10 及以上版本。' -ForegroundColor Red
            Write-Host '请先安装 Python 3.12（安装时建议勾选 "Add python.exe to PATH"）：'
            Write-Host '  下载地址: https://www.python.org/downloads/'
            Write-Host '  或打开终端运行: winget install Python.Python.3.12'
            Write-Host ''
            throw 'Python 3.10+ is required.'
        }
        Write-Host ('Using Python: ' + $sysPy.Exe + ' (' + $sysPy.Version + ')')
        $code = Invoke-Live -Exe $sysPy.Exe -Arguments ($sysPy.Prefix + @('-m', 'venv', $venv))
    }
    if ($code -ne 0) { throw 'Could not create the Python environment.' }
}

$hasWheels = (Test-Path -LiteralPath $wheels) -and ((Get-ChildItem -LiteralPath $wheels -Filter '*.whl' -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)
if ($hasWheels) {
    $code = Invoke-Live -Exe $python -Arguments @('-m', 'pip', '--isolated', '--disable-pip-version-check', 'install', '--quiet', '--no-index', '--find-links', '.\wheels', '-r', 'requirements-autostudy.txt')
    if ($code -ne 0) { throw 'Could not install the bundled Python dependencies.' }
} else {
    $check = Invoke-Quiet -Exe $python -Arguments @('-c', 'import bs4, playwright, requests')
    if ($check.Code -ne 0) {
        Write-Host '首次运行正在在线安装 Python 依赖（beautifulsoup4、playwright、requests）...'
        $code = Invoke-Live -Exe $python -Arguments @('-m', 'pip', '--disable-pip-version-check', 'install', '-r', 'requirements-autostudy.txt')
        if ($code -ne 0) {
            Write-Host '正在使用兼容版本重试安装 Python 依赖...'
            $code = Invoke-Live -Exe $python -Arguments @('-m', 'pip', '--disable-pip-version-check', 'install', 'beautifulsoup4', 'playwright', 'requests')
        }
        if ($code -ne 0) {
            Write-Host '正在切换国内镜像源重试安装 Python 依赖...'
            $code = Invoke-Live -Exe $python -Arguments @('-m', 'pip', '--disable-pip-version-check', 'install', '-i', 'https://pypi.tuna.tsinghua.edu.cn/simple', 'beautifulsoup4', 'playwright', 'requests')
            if ($code -ne 0) { throw 'Could not install Python dependencies. Check your network and retry.' }
        }
    }
}

if ($PythonOnly) { return }

$browserCheck = Invoke-Quiet -Exe $python -Arguments @('-c', 'from AutoStudy.browser_player import installed_browser; raise SystemExit(0 if installed_browser() else 2)')
if ($browserCheck.Code -eq 0) { return }
if ($browserCheck.Code -ne 2) { throw 'Could not detect Chrome or Edge.' }

$chromiumCheck = Invoke-Quiet -Exe $python -Arguments @('-c', 'from pathlib import Path; from playwright.sync_api import sync_playwright; p = sync_playwright().start(); exists = Path(p.chromium.executable_path).is_file(); p.stop(); raise SystemExit(0 if exists else 2)')
if ($chromiumCheck.Code -eq 2) {
    Write-Host 'Downloading Chromium. This is required on the first run.'
    $code = Invoke-Live -Exe $python -Arguments @('-m', 'playwright', 'install', 'chromium', '--no-shell')
    if ($code -ne 0) { throw 'Could not download Chromium. Check your connection and retry.' }
} elseif ($chromiumCheck.Code -ne 0) {
    throw 'Could not locate Chromium.'
}
