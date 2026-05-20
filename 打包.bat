@echo off
chcp 65001 >nul
REM Wrapper: Web pack by default. See scripts\pack.bat (Chinese messages there).
cd /d "%~dp0"
call "%~dp0scripts\pack.bat" %*
set "PACK_ERR=%ERRORLEVEL%"
if not "%PACK_ERR%"=="0" (
  echo.
  echo Pack FAILED. Exit code: %PACK_ERR%  Scroll up for errors.
) else (
  echo.
  echo Pack completed OK.
)
echo.
pause
exit /b %PACK_ERR%
