@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
cd /d "%~dp0"

if not exist ".git" (
    echo [错误] 本目录尚未初始化 Git。
    exit /b 1
)

echo.
echo ===== VideoClipGroup 开发记录 =====
echo.

echo --- 今日提交 ---
git log --since=midnight --pretty=format:"  %%h  %%ad  %%s" --date=format:"%%H:%%M" 2>nul
if errorlevel 1 goto :no_today
for /f %%A in ('git log --since=midnight --oneline 2^>nul ^| find /c /v ""') do set TODAY_COUNT=%%A
if "%TODAY_COUNT%"=="0" echo   （今日尚无提交）
echo.

echo --- 最近 7 天 ---
git log --since="7 days ago" --pretty=format:"  %%ad  %%h  %%s" --date=short
echo.
echo.

echo --- 按日汇总（最近 30 天）---
powershell -NoProfile -Command ^
  "$logs = git log -30 --pretty=format:'%%ad|%%s' --date=short 2>$null; if (-not $logs) { Write-Host '  （尚无提交）'; exit }; $logs | ForEach-Object { $p = $_ -split '\\|',2; [PSCustomObject]@{Date=$p[0]; Msg=$p[1]} } | Group-Object Date | Sort-Object Name -Descending | ForEach-Object { Write-Host ''; Write-Host $_.Name; $_.Group | ForEach-Object { Write-Host ('  - ' + $_.Msg) } }"
echo.

echo 提示：收工前执行  git add -A ^&^& git commit -m "2026-05-18: 今日做了什么"
echo       提交信息建议以日期开头，便于按天检索。
echo.
exit /b 0

:no_today
echo   （无法读取 Git 日志）
exit /b 1
