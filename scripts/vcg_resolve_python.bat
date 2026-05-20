@echo off
REM Resolve which python.exe to use (call from 启动.bat / pack.bat after cd to repo root).
REM Priority: VCG_PYTHON env, python_exe_path.txt, .venv, CONDA_PREFIX, then python on PATH.
REM Double-clicking bat does not activate conda; use python_exe_path.txt with one full path per line.

set "VCG_PY=python"

if defined VCG_PYTHON (
  if exist "%VCG_PYTHON%" set "VCG_PY=%VCG_PYTHON%"
)

if "%VCG_PY%"=="python" if exist "%CD%\python_exe_path.txt" (
  for /f "usebackq delims=" %%A in ("%CD%\python_exe_path.txt") do (
    set "VCG_PY=%%A"
    goto :_after_txt
  )
)
:_after_txt
if "%VCG_PY%"=="" set "VCG_PY=python"

if "%VCG_PY%"=="python" if exist "%CD%\.venv\Scripts\python.exe" (
  set "VCG_PY=%CD%\.venv\Scripts\python.exe"
)

if "%VCG_PY%"=="python" if defined CONDA_PREFIX (
  if exist "%CONDA_PREFIX%\python.exe" set "VCG_PY=%CONDA_PREFIX%\python.exe"
)

if not "%VCG_PY%"=="python" (
  if not exist "%VCG_PY%" (
    echo [vcg] 配置的 Python 不存在: %VCG_PY%
    set "VCG_PY=python"
  )
)

echo [vcg] Python: %VCG_PY%
exit /b 0
