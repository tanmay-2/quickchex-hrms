# ==============================================================================
# QUICKCHEX HRMS BACKEND - RESTORE_DATABASE.PY
# Path: Attendance-portal/backend/restore_database.py
# Purpose: Locate psql.exe, read DATABASE_URL from backend .env, restore attendance_db_backup.sql into PostgreSQL, and verify employee/user counts.
# Connects to: Attendance-portal/backend/.env (DATABASE_URL), attendance_db_backup.sql, and PostgreSQL tables profile_master and users.
# Primary Functions:
#   • find_psql()
#   • main()
# ==============================================================================

# Import os to build file paths and copy environment variables for subprocesses.
import os
# Import glob to search standard Windows PostgreSQL installation folders.
import glob
# Import subprocess to run system lookup commands (`where psql`) and invoke `psql.exe`.
import subprocess
# Import psycopg2 to verify restored row counts directly in PostgreSQL.
import psycopg2

# Function: find_psql
# Purpose: Find the full path to psql.exe via PATH or standard Windows PostgreSQL install directories.
# Inputs: None.
# Outputs: Path string to psql.exe, or None if not found.
def find_psql():
    # 1. Check in PATH using the Windows `where` command.
    try:
        res = subprocess.run(["where", "psql"], capture_output=True, text=True)
        # Return the first non-empty match if `where` succeeds.
        if res.returncode == 0:
            lines = [l.strip() for l in res.stdout.strip().splitlines() if l.strip()]
            if lines:
                return lines[0]
    except Exception:
        # Ignore PATH lookup errors and fall back to inspecting Program Files.
        pass

    # 2. Check standard Windows PostgreSQL installation paths, newest version first.
    patterns = [
        r"C:\Program Files\PostgreSQL\*\bin\psql.exe",
        r"C:\Program Files (x86)\PostgreSQL\*\bin\psql.exe",
    ]
    for pat in patterns:
        matches = glob.glob(pat)
        if matches:
            matches.sort(reverse=True)
            return matches[0]

    # Return None if psql.exe cannot be found anywhere on disk.
    return None

# Function: main
# Purpose: Parse DATABASE_URL from .env, execute psql to restore attendance_db_backup.sql, and print table count verification.
# Inputs: None (reads .env and attendance_db_backup.sql from the script directory).
# Outputs: None (restores data into PostgreSQL and logs status to stdout).
def main():
    print("=" * 60)
    print(" Quickchex HRMS — Database Restore Utility")
    print("=" * 60)

    # 1. Read target database URL from the backend .env file.
    env_file = os.path.join(os.path.dirname(__file__), ".env")
    db_url = None
    if os.path.exists(env_file):
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                # Take the first active DATABASE_URL entry while skipping commented lines.
                if line.startswith("DATABASE_URL=") and not line.startswith("#"):
                    db_url = line.split("=", 1)[1].strip()
                    break

    # Stop early if .env is missing or does not define DATABASE_URL.
    if not db_url:
        print("ERROR: DATABASE_URL not found in .env!")
        return

    print(f"Target Database URL: {db_url}")

    # Parse postgresql://user:pass@host:port/dbname connection parts with regex.
    import re
    m = re.match(r"postgresql(?:\+psycopg2)?://([^:]+):([^@]+)@([^:/]+):(\d+)/(.+)", db_url)
    if not m:
        print("ERROR: Could not parse DATABASE_URL:", db_url)
        return

    # Unpack parsed PostgreSQL connection fields and strip any query parameters from dbname.
    user, password, host, port, dbname = m.groups()
    if "?" in dbname:
        dbname = dbname.split("?")[0]

    # Locate the SQL dump file beside this script and verify it exists.
    sql_file = os.path.join(os.path.dirname(__file__), "attendance_db_backup.sql")
    if not os.path.exists(sql_file):
        print(f"ERROR: Backup file '{sql_file}' not found!")
        return

    # Show the backup file size in megabytes before starting the restore.
    file_size_mb = os.path.getsize(sql_file) / (1024 * 1024)
    print(f"Backup file: {sql_file} ({file_size_mb:.2f} MB)")

    # Locate psql.exe on the machine before invoking restore.
    psql_path = find_psql()
    if not psql_path:
        print("ERROR: psql.exe not found on system! Please ensure PostgreSQL is installed.")
        return

    print(f"Using psql: {psql_path}")
    print(f"Restoring into: {dbname} on {host}:{port}...")

    # Copy current environment variables and pass PGPASSWORD so psql does not prompt interactively.
    env = os.environ.copy()
    env["PGPASSWORD"] = password

    # Build the psql command to execute the SQL backup file against the target database.
    cmd = [
        psql_path,
        "-h", host,
        "-p", port,
        "-U", user,
        "-d", dbname,
        "-f", sql_file,
    ]

    # Run psql and show truncated stderr output if any SQL warnings or errors occurred.
    res = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print("psql warnings/output:")
        print(res.stderr[:500])

    # Verify restored counts by querying profile_master and users directly.
    try:
        conn = psycopg2.connect(host=host, port=port, user=user, password=password, dbname=dbname)
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM profile_master;")
        emp_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM users;")
        user_count = cur.fetchone()[0]
        conn.close()
        print("\n" + "=" * 60)
        print(f"  SUCCESS! Restored {emp_count} employees and {user_count} users into {dbname}!")
        print("=" * 60)
    except Exception as e:
        print("Verification note:", e)

# Run the restore tool when executed as the main script.
if __name__ == "__main__":
    main()
