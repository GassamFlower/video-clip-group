@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
cd /d "%~dp0"

if not exist ".git" (
    echo [错误] 本目录尚未初始化 Git。
    exit /b 1
)

for /f "tokens=1-3 delims=/ " %%a in ('date /t') do set D=%%a
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set D=%%t

set /p MSG=请输入今日工作摘要（回车则用默认）: 
if "%MSG%"=="" set MSG=日常开发

echo.
echo 将提交: %D%: %MSG%
echo.
git status -s
echo.
set /p CONFIRM=确认提交？[Y/N]: 
if /i not "%CONFIRM%"=="Y" (
    echo 已取消。
    exit /b 0
)

git add -A
git commit -m "%D%: %MSG%"
if errorlevel 1 (
    echo [提示] 若无变更，可能无需提交。
    exit /b 1
)

echo.
echo 提交完成。运行 每日记录.bat 可查看按日汇总。
exit /b 0
