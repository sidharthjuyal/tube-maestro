@echo off
rem Opens the local Tube Maestro dashboard. Close this window to stop it.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m yt_hands ui
pause
