@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
chcp 65001 >nul
where.exe python >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.10 or later before running the demo.
    pause
    exit /b 1
)
python "%~dp0tools\demo.py" %*
set "RESULT=%ERRORLEVEL%"
if "%RESULT%"=="2" echo See README.md for setup, supported formats and troubleshooting.
if not defined WTM_NO_PAUSE pause
exit /b %RESULT%
