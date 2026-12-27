[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Venv = Join-Path $Root '.venv'
$Python = Join-Path $Venv 'Scripts\python.exe'
function Invoke-Checked([string]$File, [string[]]$Arguments) {
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "命令失败，退出码 $LASTEXITCODE：$File $($Arguments -join ' ')" }
}
function Resolve-Python312 {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $launcher) { return $null }
    $candidate = (& $launcher.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -eq 0 -and $candidate -and (Test-Path $candidate)) {
        $probe = (& $candidate --version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $probe -match '^Python \d+\.\d+') { return $candidate }
    }
    return $null
}
if (Test-Path $Python) {
    & $Python -c 'import sys' *> $null
    if ($LASTEXITCODE -ne 0) { throw '仓库 .venv 已损坏。请先备份个人数据，再删除 .venv 后重试。' }
    $version = & $Python -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
    if ($version.Trim() -notin @('3.12', '3.14')) { throw '仓库 .venv 不是 Python 3.12 或 3.14。请先备份个人数据，再删除 .venv 后重试。' }
} else {
    $base = Resolve-Python312
    if (-not $base) {
        $system = Get-Command python -ErrorAction SilentlyContinue
        if (-not $system) { throw '未找到可用的 Python 3.12 或 3.14。请安装 Python 3.12 x64。' }
        $base = $system.Source
    }
    Push-Location $Root
    try { Invoke-Checked $base @('-m', 'venv', '.venv') } finally { Pop-Location }
}
Push-Location $Root
try {
    Invoke-Checked $Python @('-m', 'pip', 'install', '--requirement', 'src/requirements.txt')
    Invoke-Checked $Python @('scripts/check-env.py')
} finally { Pop-Location }
Write-Host "环境已固定到 $Python"
