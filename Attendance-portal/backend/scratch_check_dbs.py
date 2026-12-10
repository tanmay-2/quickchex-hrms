# ==============================================================================
# QUICKCHEX HRMS BACKEND - SCRATCH_CHECK_DBS.PY
# Path: Attendance-portal/backend/scratch_check_dbs.py
# Purpose: Quick diagnostic script that lists table counts in local PostgreSQL hrms_db (port 5433) and SQLite app/attendance.db side by side.
# Connects to: Local PostgreSQL database hrms_db on 127.0.0.1:5433 and legacy SQLite file app/attendance.db.
# ==============================================================================

# Import database drivers for PostgreSQL (psycopg2) and SQLite (sqlite3).
import psycopg2
import sqlite3

# Connect to local PostgreSQL hrms_db on port 5433 and fetch all public table names.
pg = psycopg2.connect('postgresql://postgres:root@127.0.0.1:5433/hrms_db')
cur = pg.cursor()
cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name")
pg_tables = [r[0] for r in cur.fetchall()]
print(f"PostgreSQL tables count: {len(pg_tables)}")

# Count rows in each PostgreSQL table and display non-empty or key user/attendance tables.
for t in pg_tables:
    try:
        cur.execute(f'SELECT count(*) FROM "{t}"')
        cnt = cur.fetchone()[0]
        if cnt > 0 or 'attend' in t or 'user' in t or 'profile' in t:
            print(f"  PG: {t} -> {cnt} rows")
    except Exception as e:
        # Roll back failed count queries so subsequent tables can still be inspected.
        pg.rollback()

# Connect to the local SQLite database file and fetch all table names alphabetically.
sl = sqlite3.connect('app/attendance.db')
scur = sl.cursor()
scur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
sl_tables = [r[0] for r in scur.fetchall()]
print(f"\nSQLite tables count: {len(sl_tables)}")
# Count and print rows for every non-empty SQLite table.
for t in sl_tables:
    scur.execute(f'SELECT count(*) FROM "{t}"')
    cnt = scur.fetchone()[0]
    if cnt > 0:
        print(f"  SQLite: {t} -> {cnt} rows")
