@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
chcp 65001 >nul
where.exe python >nul 2>nul
if errorlevel 1 (
  echo Please install Python 3.10+ and follow README.md.
  if not defined WTM_NO_PAUSE pause
  exit /b 1
)
pushd "%~dp0"
python -c "import numpy, PIL" >nul 2>nul
if errorlevel 1 (
  echo Install the local Python dependencies first:
  echo python -m pip install -r requirements.txt
  popd
  if not defined WTM_NO_PAUSE pause
  exit /b 2
)
python tools\install_skill.py %*
set "RESULT=%ERRORLEVEL%"
popd
if not defined WTM_NO_PAUSE pause
exit /b %RESULT%
