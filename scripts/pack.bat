@echo off
chcp 65001 >nul
REM 打包：默认 web（npm build + PyInstaller）；可选 frontend 仅构建前端
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"
call "%~dp0vcg_resolve_python.bat"

set "MODE=%~1"
if "%MODE%"=="" set "MODE=web"

if /i "%MODE%"=="frontend" goto pack_frontend
if /i "%MODE%"=="web" goto pack_web

echo 用法: 打包.bat  [web ^| frontend]
echo   web       默认，输出 dist\VideoClipGroupWeb
echo   frontend  仅 npm run build
exit /b 1

:pack_frontend
call :sub_npm_build
if errorlevel 1 exit /b 1
echo [完成] %ROOT%\frontend\dist
echo 启动: 启动.bat
exit /b 0

:pack_web
"%VCG_PY%" -c "import PyInstaller" 2>nul
if errorlevel 1 (
  echo [错误] 未安装 PyInstaller: "%VCG_PY%" -m pip install pyinstaller
  exit /b 1
)
call :sub_npm_build
if errorlevel 1 exit /b 1
cd /d "%ROOT%"
"%VCG_PY%" -c "import ffmpeg" 2>nul
if errorlevel 1 (
  echo [错误] 请: "%VCG_PY%" -m pip install -r requirements-web.txt
  exit /b 1
)
echo [web] PyInstaller 打包中...
"%VCG_PY%" -m PyInstaller -y VideoClipGroupWeb.spec
if errorlevel 1 exit /b 1
set "OUT=%ROOT%\dist\VideoClipGroupWeb"
if exist "%OUT%" call :write_dist_extras "%OUT%"
echo [完成] %OUT%
exit /b 0

:write_dist_extras
set "DIR=%~1"
> "%DIR%\使用说明.txt" (
  echo VideoClipGroup Web 免 Python 版
  echo.
  echo 启动: 双击 VideoClipGroupWeb.exe，浏览器打开 http://127.0.0.1:3000
  echo 闪退: 运行 START_WEB_DEBUG.bat 或查看 VideoClipGroupWeb_error.log
  echo 数据: 与 exe 同级的 config、inputs、outputs
  echo 端口: 环境变量 VIDEOCLIPGROUP_PORT
)
> "%DIR%\START_WEB_DEBUG.bat" (
  echo @echo off
  echo cd /d "%%~dp0"
  echo VideoClipGroupWeb.exe
  echo pause
)
goto :eof

:sub_npm_build
cd /d "%ROOT%\frontend"
where npm >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 npm
  exit /b 1
)
if not exist "node_modules" (
  call npm install
  if errorlevel 1 exit /b 1
)
call npm run build
if errorlevel 1 exit /b 1
goto :eof
