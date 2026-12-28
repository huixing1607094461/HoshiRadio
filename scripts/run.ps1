[CmdletBinding()]
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$AppArguments)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw '未找到仓库虚拟环境。请先运行 .\scripts\setup.ps1。' }
Push-Location $Root
try { & $Python 'scripts/check-env.py'; if ($LASTEXITCODE -ne 0) { throw '项目依赖检查失败。请运行 .\scripts\setup.ps1。' }; & $Python 'src/Hasu.py' @AppArguments; exit $LASTEXITCODE } finally { Pop-Location }
