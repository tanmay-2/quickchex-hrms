# ==============================================================================
# QUICKCHEX HRMS BACKEND - SETUP_AND_MIGRATE_POSTGRES.PY
# Path: setup_and_migrate_postgres.py
# Purpose: Root launcher wrapper that executes the backend PostgreSQL setup and
#          migration script using the backend virtualenv Python when present.
# Connects to: migrate_postgres.bat and Attendance-portal/backend/setup_and_migrate_postgres.py
# ==============================================================================

#!/usr/bin/env python3
"""
Root Wrapper for Quickchex PostgreSQL Setup & Migration Tool
Runs Attendance-portal/backend/setup_and_migrate_postgres.py
"""
# Import sys for CLI argument forwarding, stdout encoding setup, and exit codes
import sys

# Ensure console output uses UTF-8 on Windows so special characters do not crash prints
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    # Ignore if the stream does not support runtime encoding reconfiguration
    pass

# Import subprocess to spawn the real migration script in a child process
import subprocess
# Import Path to build OS-independent file paths
from pathlib import Path

# Resolve the monorepo root folder where this wrapper script sits
ROOT_DIR = Path(__file__).resolve().parent
# Point to the main PostgreSQL setup/migration script inside the backend folder
TARGET_SCRIPT = ROOT_DIR / "Attendance-portal" / "backend" / "setup_and_migrate_postgres.py"

# Build the expected path to the backend virtual environment Python executable
VENV_PYTHON = ROOT_DIR / "Attendance-portal" / "backend" / ".venv" / ("Scripts" if sys.platform == "win32" else "bin") / ("python.exe" if sys.platform == "win32" else "python")

# Prefer the backend virtualenv Python so installed packages match; fall back to current Python
python_bin = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable

# Construct the command list with all CLI flags passed to this wrapper
cmd = [python_bin, str(TARGET_SCRIPT)] + sys.argv[1:]

# Run the migration script and forward its exit code to the caller
try:
    exit_code = subprocess.call(cmd)
    sys.exit(exit_code)
except KeyboardInterrupt:
    # Exit cleanly with standard SIGINT status code (130) if the user cancels with Ctrl+C
    print("\nProcess interrupted by user.")
    sys.exit(130)
