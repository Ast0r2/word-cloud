param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# 找一个可用的 Python。也可以用 -Python 指定完整路径，或设置 PYTHON 环境变量。
$pythonArgs = @()
if (-not $Python) {
    if ($env:PYTHON) {
        $Python = $env:PYTHON
    } else {
        $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
        if ($pythonCmd) {
            $Python = $pythonCmd.Source
        } else {
            $pyCmd = Get-Command py -ErrorAction SilentlyContinue
            if ($pyCmd) {
                $Python = $pyCmd.Source
                $pythonArgs = @("-3")
            }
        }
    }
}

if (-not $Python) {
    Write-Host "没有找到 Python。请先安装 Python 3.10 或更高版本，并勾选 Add python.exe to PATH。" -ForegroundColor Yellow
    Write-Host "也可以运行：.\setup.ps1 -Python 'C:\路径\python.exe'"
    exit 1
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "正在创建虚拟环境 .venv ..."
    & $Python @pythonArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host "创建虚拟环境失败。请检查 Python 版本（需要 3.10+）。" -ForegroundColor Red
        exit 1
    }
}

Write-Host "正在安装 Python 依赖 ..."
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "依赖安装失败，请检查网络后重试。" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot ".env"))) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot ".env.example") -Destination (Join-Path $PSScriptRoot ".env")
    Write-Host ""
    Write-Host "已创建 .env。请打开它，把 ADMIN_KEY 和 SECRET_KEY 改成你自己的随机长字符串，再启动程序。" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "安装完成。本地预览：" -ForegroundColor Green
Write-Host "  1. 编辑 .env，设置 ADMIN_KEY 与 SECRET_KEY（PUBLIC_BASE_URL 可保留 http://127.0.0.1:8000）"
Write-Host "  2. 运行 .\start.ps1"
Write-Host "正式上课建议直接使用 Railway 免费托管，步骤见 README.md / RAILWAY_DEPLOY.md。"
