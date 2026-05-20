@echo off
chcp 65001 >nul
REM 启动 Web：FastAPI + frontend\dist，默认 http://127.0.0.1:3000
setlocal
cd /d "%~dp0"
call "%~dp0scripts\vcg_resolve_python.bat"

if not exist "frontend\dist\index.html" (
  echo [错误] 未找到 frontend\dist\index.html
  echo 请先: cd frontend ^&^& npm run build   或   打包.bat frontend
  exit /b 1
)

if "%VIDEOCLIPGROUP_PORT%"=="" set "VIDEOCLIPGROUP_PORT=3000"
if "%VIDEOCLIPGROUP_WHISPER_MODEL_DIR%"=="" set "VIDEOCLIPGROUP_WHISPER_MODEL_DIR=%CD%\models\faster-whisper"

echo 启动 http://127.0.0.1:%VIDEOCLIPGROUP_PORT%  （Ctrl+C 结束）
if not defined VIDEOCLIPGROUP_OPEN_BROWSER set "VIDEOCLIPGROUP_OPEN_BROWSER=0"
echo Python: %VCG_PY%
"%VCG_PY%" backend\web_entry.py
exit /b %ERRORLEVEL%
