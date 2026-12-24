@echo off
rem Windows: installs on first run, indexes the policies, starts the server.
cd /d "%~dp0"
if not exist .venv python -m venv .venv
if not exist .venv\Scripts\python.exe (echo Install Python 3.10 or newer from python.org first. & pause & exit /b 1)
.venv\Scripts\python -m pip install -q -r requirements.txt
if errorlevel 1 (echo Package installation failed. & pause & exit /b 1)
if not exist .env (copy .env.example .env >nul & echo Created .env - add your API key there for written answers.)
.venv\Scripts\python -m app.cli ingest
echo Open http://127.0.0.1:8000
.venv\Scripts\python -m app.cli serve
pause
