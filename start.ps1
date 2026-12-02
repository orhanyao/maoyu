$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    Write-Host '请先按 README 创建 .venv 并安装 requirements.txt。'
    exit 1
}
if (-not $env:MAOYU_MODEL_MODE) {
    $env:MAOYU_MODEL_MODE = 'lightweight'
}
Write-Host "猫遇启动中，识别模式: $env:MAOYU_MODEL_MODE"
Write-Host '浏览器访问 http://127.0.0.1:8000 。按 Ctrl+C 停止。'
& $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port 8000
