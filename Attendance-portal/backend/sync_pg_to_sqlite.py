# ==============================================================================
# QUICKCHEX HRMS BACKEND - SYNC_PG_TO_SQLITE.PY
# Path: Attendance-portal/backend/sync_pg_to_sqlite.py
# Purpose: Copy prioritized core and monthly HRMS tables from local PostgreSQL hrms_db (port 5433) down to SQLite app/attendance.db.
# Connects to: Local PostgreSQL hrms_db on 127.0.0.1:5433 and legacy SQLite file app/attendance.db.
# Primary Functions:
#   • sync()
# ==============================================================================

# Import PostgreSQL driver, SQLite driver, and JSON serializer.
import psycopg2
import sqlite3
import json

# Function: sync
# Purpose: Read rows for a fixed priority list of tables from PostgreSQL and overwrite matching tables in SQLite.
# Inputs: None (connects directly to 127.0.0.1:5433 and app/attendance.db).
# Outputs: None (commits SQLite updates and logs copied row counts).
def sync():
    # Open database connections and cursors to PostgreSQL and local SQLite.
    pg = psycopg2.connect('postgresql://postgres:root@127.0.0.1:5433/hrms_db')
    sl = sqlite3.connect('app/attendance.db')
    
    pg_cur = pg.cursor()
    sl_cur = sl.cursor()
    
    # Get all existing user table names in SQLite, ignoring sqlite_sequence.
    sl_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence';")
    sl_tables = [r[0] for r in sl_cur.fetchall()]
    
    # Ordered list of core and monthly dynamic tables to replicate from PostgreSQL to SQLite.
    priority_tables = [
        'policies',
        'leave_requests',
        'regularizations',
        'profile_master',
        'users',
        'leave_balances',
        'client_sites',
        'attendance_settings',
        'employee_work_mode_assignments',
        'holidays',
        'daily_tasks',
        'notifications',
        'organization_calendar',
        'monthly_sheets',
        'payroll_profiles',
        'payslips',
        'tickets',
        'attendance_2026_09',
        'attendance_2026_10',
        'attendance_2026_11',
        'regularization_2026_09',
        'regularization_2026_10',
        'regularization_2026_11',
        'leave_2026_09',
        'leave_2026_10',
        'leave_2026_11',
        'tasks_2026_09',
        'tasks_2026_10',
        'tasks_2026_11'
    ]
    
    for tbl in priority_tables:
        # Skip any table not present in SQLite.
        if tbl not in sl_tables:
            continue
            
        # Query source row count in PostgreSQL, rolling back and skipping if table is missing.
        try:
            pg_cur.execute(f'SELECT count(*) FROM "{tbl}"')
            pg_cnt = pg_cur.fetchone()[0]
        except Exception:
            pg.rollback()
            continue
            
        # Leave SQLite untouched when the PostgreSQL table has zero rows.
        if pg_cnt == 0:
            continue
            
        # Get SQLite table column names.
        sl_cur.execute(f'PRAGMA table_info("{tbl}")')
        sl_cols = [c[1] for c in sl_cur.fetchall()]
        
        # Get PostgreSQL table column names and data types.
        pg_cur.execute(f"""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_schema = 'public' AND table_name = '{tbl}'
        """)
        pg_col_dict = {r[0]: r[1] for r in pg_cur.fetchall()}
        
        # Intersect columns so INSERT only references columns shared by both schemas.
        common_cols = [c for c in sl_cols if c in pg_col_dict]
        if not common_cols:
            continue
            
        cols_str = ", ".join([f'"{c}"' for c in common_cols])
        placeholders = ", ".join(["?" for _ in common_cols])
        
        # Read all rows for common columns from PostgreSQL.
        pg_cur.execute(f'SELECT {cols_str} FROM "{tbl}"')
        rows = pg_cur.fetchall()
        
        # Clear existing rows in SQLite table before bulk insert to prevent duplicate primary keys.
        sl_cur.execute(f'DELETE FROM "{tbl}"')
        
        # Format PostgreSQL dicts/lists as JSON strings and booleans as 1/0 for SQLite.
        formatted_rows = []
        for row in rows:
            formatted_row = []
            for val, col_name in zip(row, common_cols):
                if isinstance(val, (dict, list)):
                    formatted_row.append(json.dumps(val))
                elif isinstance(val, bool):
                    formatted_row.append(1 if val else 0)
                else:
                    formatted_row.append(val)
            formatted_rows.append(tuple(formatted_row))
            
        # Batch insert synced rows into SQLite and commit per table.
        sl_cur.executemany(f'INSERT INTO "{tbl}" ({cols_str}) VALUES ({placeholders})', formatted_rows)
        sl.commit()
        print(f"Synced {len(formatted_rows)} rows into SQLite table '{tbl}'")
        
    # Close both connections after all tables finish syncing.
    pg.close()
    sl.close()
    print("All tables synced successfully from PostgreSQL to SQLite!")

# Execute sync when run as a standalone script.
if __name__ == '__main__':
    sync()
