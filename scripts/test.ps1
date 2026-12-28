[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$TestArguments = @(),
    [Parameter()][Alias('p')][string]$Pattern
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw '未找到仓库虚拟环境。请先运行 .\scripts\setup.ps1。' }
Push-Location $Root
try {
    # The native title and playback fullscreen tests need real Windows handles.
    if (-not $env:QT_QPA_PLATFORM) { $env:QT_QPA_PLATFORM = 'windows' }
    $env:PYTHONPATH = 'tests'
    & $Python 'scripts/check-env.py'
    if ($LASTEXITCODE -ne 0) { throw '项目依赖检查失败。请运行 .\scripts\setup.ps1。' }
    if ($Pattern) { $TestArguments = @('-p', $Pattern) + $TestArguments }
    & $Python '-m' 'unittest' 'discover' '-s' 'tests' '-v' @TestArguments
    exit $LASTEXITCODE
} finally { Pop-Location }
