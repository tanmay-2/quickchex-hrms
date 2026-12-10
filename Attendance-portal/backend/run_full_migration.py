# ==============================================================================
# QUICKCHEX HRMS BACKEND - RUN_FULL_MIGRATION.PY
# Path: Attendance-portal/backend/run_full_migration.py
# Purpose: Copy all matching tables and rows from local SQLite app/attendance.db into local PostgreSQL hrms_db with upsert and sequence sync.
# Connects to: Legacy SQLite file app/attendance.db and local PostgreSQL instance on 127.0.0.1:5433.
# Primary Functions:
#   • migrate_all_sqlite_to_postgres()
# ==============================================================================

# Import sys and sqlite3 for console encoding handling and reading SQLite tables.
import sys
import sqlite3
# Import psycopg2 for writing rows directly into PostgreSQL.
import psycopg2
# Import json, Decimal, and datetime for data serialization and date/decimal compatibility.
import json
from decimal import Decimal
import datetime

# Configure stdout for UTF-8 so emoji log messages do not crash on Windows consoles.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

# Function: migrate_all_sqlite_to_postgres
# Purpose: Discover every table in SQLite, match columns with PostgreSQL, upsert rows safely, reset ID sequences, and verify final counts.
# Inputs: None (uses hardcoded local PostgreSQL URL and app/attendance.db).
# Outputs: None (commits migrated tables and prints per-table sync totals).
def migrate_all_sqlite_to_postgres():
    # Define target local PostgreSQL URL and legacy SQLite file path.
    pg_url = 'postgresql://postgres:root@127.0.0.1:5433/hrms_db'
    sqlite_path = 'app/attendance.db'

    print("Connecting to PostgreSQL and SQLite...")
    # Open connections and cursors for both PostgreSQL and SQLite.
    pg = psycopg2.connect(pg_url)
    sl = sqlite3.connect(sqlite_path)
    # Allow accessing SQLite columns by column name instead of numeric index.
    sl.row_factory = sqlite3.Row
    pg_cur = pg.cursor()
    sl_cur = sl.cursor()

    # Get all user table names in SQLite sorted alphabetically, excluding internal sqlite_* tables.
    sl_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [r[0] for r in sl_cur.fetchall()]

    # Iterate over every SQLite table and sync matching columns to PostgreSQL.
    for tbl in tables:
        # Check if table exists in PostgreSQL and inspect its column names and data types.
        pg_cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (tbl,))
        pg_col_info = pg_cur.fetchall()
        if not pg_col_info:
            print(f"⏩ Table {tbl} does not exist in PostgreSQL, skipping...")
            continue

        # Map PostgreSQL column names to lowercase SQL data types.
        pg_cols = {r[0]: r[1] for r in pg_col_info}

        # Fetch SQLite column metadata and keep only columns present in both databases.
        sl_cur.execute(f'PRAGMA table_info("{tbl}")')
        sl_cols = [c[1] for c in sl_cur.fetchall()]

        common_cols = [c for c in sl_cols if c in pg_cols]
        if not common_cols:
            continue

        # Read all rows from the current SQLite table; skip empty tables.
        sl_cur.execute(f'SELECT * FROM "{tbl}"')
        s_rows = sl_cur.fetchall()
        if not s_rows:
            continue

        # Process each row, convert values to match PostgreSQL types, and build an upsert query.
        inserted_count = 0
        for r in s_rows:
            d = dict(r)
            # Omit None id values so PostgreSQL can auto-generate serial IDs cleanly.
            row_cols = [c for c in common_cols if not (c == 'id' and d.get('id') is None)]
            cols_str = ", ".join([f'"{c}"' for c in row_cols])
            placeholders = ", ".join(["%s" for _ in row_cols])

            # Normalize Python values based on the destination PostgreSQL column type.
            vals = []
            for c in row_cols:
                v = d[c]
                col_type = pg_cols[c].lower()
                if isinstance(v, (dict, list)):
                    vals.append(json.dumps(v))
                elif "bool" in col_type and v is not None:
                    vals.append(bool(v))
                elif ("date" in col_type or "time" in col_type) and isinstance(v, str):
                    vals.append(v.strip() if v.strip() else None)
                elif v == "":
                    vals.append(None)
                else:
                    vals.append(v)

            # Determine conflict clause so existing rows update or skip gracefully.
            if "id" in row_cols:
                conflict_clause = 'ON CONFLICT ("id") DO UPDATE SET ' + ", ".join([f'"{c}" = EXCLUDED."{c}"' for c in row_cols if c != 'id'])
            elif tbl == "profile_master" and "emp_code" in row_cols:
                conflict_clause = 'ON CONFLICT ("emp_code") DO NOTHING'
            elif tbl == "users" and "empcode" in row_cols:
                conflict_clause = 'ON CONFLICT ("empcode") DO NOTHING'
            else:
                conflict_clause = ""


            # Execute parameterized INSERT for this row, rolling back the table batch on error.
            insert_sql = f'INSERT INTO "{tbl}" ({cols_str}) VALUES ({placeholders}) {conflict_clause}'
            try:
                pg_cur.execute(insert_sql, vals)
                inserted_count += 1
            except Exception as e:
                pg.rollback()
                print(f"Error inserting into {tbl}: {e}")
                break

        else:
            # Commit all rows for this table once the loop finishes without errors.
            pg.commit()
            # Reset PostgreSQL sequence if the table has a serial id column.
            if "id" in common_cols:
                try:
                    pg_cur.execute(f"SELECT setval(pg_get_serial_sequence('\"{tbl}\"', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM \"{tbl}\"")
                    pg.commit()
                except Exception as seq_err:
                    pg.rollback()

            # Verify final row count in PostgreSQL and compare with SQLite count.
            pg_cur.execute(f'SELECT count(*) FROM "{tbl}"')
            final_cnt = pg_cur.fetchone()[0]
            print(f"✅ {tbl:<32} synced! SQLite: {len(s_rows)} -> PG: {final_cnt}")

    # Close both database connections after finishing all tables.
    pg.close()
    sl.close()
    print("\n🎉 Migration completed successfully!")

# Run the migration script when invoked directly.
if __name__ == '__main__':
    migrate_all_sqlite_to_postgres()
