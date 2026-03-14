@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not found.
  echo Run install.bat first.
  pause
  exit /b 1
)

echo Starting LoRA Catalog v1 alpha 3...
start "" http://127.0.0.1:5001/
call .venv\Scripts\python.exe app.py
