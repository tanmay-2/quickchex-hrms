REM ============================================================================
REM File: migrate_postgres.bat
REM Purpose: Windows batch launcher to set up the PostgreSQL database and run
REM          data migrations from the repository root.
REM Connects to: Attendance-portal\backend\.venv\Scripts\python.exe and
REM              Attendance-portal\backend\setup_and_migrate_postgres.py
REM ============================================================================
@echo off
REM Keep environment variable changes scoped strictly to this script run
setlocal
REM Switch the working directory to the root folder containing this .bat file
cd /d "%~dp0"

REM Use the backend virtual environment Python if it exists; otherwise use global python
if exist "Attendance-portal\backend\.venv\Scripts\python.exe" (
    "Attendance-portal\backend\.venv\Scripts\python.exe" "Attendance-portal\backend\setup_and_migrate_postgres.py" %*
) else (
    python "Attendance-portal\backend\setup_and_migrate_postgres.py" %*
)

REM Pause before closing the console window if no CLI arguments were passed
if "%~1"=="" (
    echo.
    pause
)
