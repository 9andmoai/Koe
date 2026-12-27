@echo off
cd /d "%~dp0"
uv sync -q || (pause & exit /b 1)
start "" ".venv\Scripts\pythonw.exe" -m koe
