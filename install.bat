@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo ===============================================
echo LoRA Catalog v1 alpha 3 Installer
echo ===============================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python launcher ^(py^) was not found.
  echo Please install Python 3.11 or newer and try again.
  pause
  exit /b 1
)

echo [1/3] Creating local virtual environment...
py -3 -m venv .venv > install_log.txt 2>&1
if errorlevel 1 goto :fail

echo [2/3] Upgrading pip...
call .venv\Scripts\python.exe -m pip install --upgrade pip >> install_log.txt 2>&1
if errorlevel 1 goto :fail

echo [3/3] Installing requirements...
call .venv\Scripts\python.exe -m pip install -r requirements.txt >> install_log.txt 2>&1
if errorlevel 1 goto :fail

echo.
echo Installation complete.
echo Use start.bat to launch LoRA Catalog v1 alpha 3.
pause
exit /b 0

:fail
echo.
echo Installation failed.
echo Check install_log.txt in this folder for details.
pause
exit /b 1
