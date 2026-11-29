# Ежедневный запуск paper trading с логом. Вызывается Планировщиком заданий Windows.
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force (Join-Path $root 'paper') | Out-Null
$log = Join-Path $root 'paper\run.log'
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
"===== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') (local) / $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm')) UTC =====" | Out-File $log -Append -Encoding utf8
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'scripts\paper_trade.py') *>&1 | Out-File $log -Append -Encoding utf8
"exit code: $LASTEXITCODE" | Out-File $log -Append -Encoding utf8
# дашборд пересобирается после записи статуса, чтобы показать результат этого запуска
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $root 'scripts\build_dashboard.py') *>&1 | Out-File (Join-Path $root 'paper\dashboard.log') -Encoding utf8
