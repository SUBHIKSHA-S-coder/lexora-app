@echo off
REM Double-click to start Lexora (sets up what is missing, then opens http://127.0.0.1:8000)
cd /d "%~dp0"
where py >nul 2>nul && (py app.py %*) || (python app.py %*)
pause
