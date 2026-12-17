$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "还没有准备好 Python 环境。请先运行 .\setup.ps1（或查看 README.md）。" -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot ".env")) -and -not $env:ADMIN_KEY) {
    Write-Host "缺少 .env 配置。请先复制 .env.example 为 .env，并设置 ADMIN_KEY 和 SECRET_KEY。" -ForegroundColor Yellow
    exit 1
}

# 让 Python 在 Windows 控制台里用 UTF-8 输出中文。
$env:PYTHONUTF8 = "1"
& $venvPython app.py
exit $LASTEXITCODE
