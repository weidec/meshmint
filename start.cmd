@echo off
rem MeshMint launcher (Windows). Extra arguments are passed to "serve".
setlocal
cd /d "%~dp0"

set "PY_CMD="
if defined MESHMINT_PYTHON (
  set "PY_CMD=%MESHMINT_PYTHON%"
) else (
  where py >nul 2>nul
  if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
  echo MeshMint needs Python 3.10 or newer.
  echo Install Python, or set MESHMINT_PYTHON to its full path.
  pause
  exit /b 1
)

%PY_CMD% -m meshmint serve %*
if errorlevel 1 pause
