# Creates dynamic monthly tables (`attendance_YYYY_MM`, `regularization_YYYY_MM`,
# `tasks_YYYY_MM`, `leave_YYYY_MM`), verifies `organization_calendar`, migrates missing
# attendance columns, and schedules monthly table creation.
# Connected to: `app.db.session.engine`, `apscheduler`, `organization_calendar`, and monthly tables.

# Configure UTF-8 console output so status messages print cleanly on Windows
import sys
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

# Standard library, SQLAlchemy text helper, background scheduler, and database engine
import datetime
import re
from sqlalchemy import text
from apscheduler.schedulers.background import BackgroundScheduler
from app.db.session import engine

# Process-local caches to avoid running repeated DDL checks on every request
_INITIALIZED_MONTHS = set()
_GLOBAL_SETUP_DONE = False
_CALENDAR_CHECKED = False

# Purpose: Create monthly attendance, regularization, task, and leave tables and indexes.
# Inputs: `for_next_month` (bool, create for next month when `target_date` is None), `target_date` (optional date).
# Outputs: None (creates missing tables/indexes and runs one-time column and calendar setup).
def create_monthly_tables(for_next_month=True, target_date=None):
    """
    Creates monthly tables for Attendance, Regularization, Daily Tasks, and Leaves.
    Uses in-memory caching to prevent redundant DDL locks during concurrent user requests.
    When target_date is provided, creates tables for that exact date's month instead.
    """
    # Resolve target year and month from `target_date` or current IST date
    if target_date is not None:
        target_month = target_date.month
        target_year = target_date.year
    else:
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today = datetime.datetime.now(ist_tz).date()

        if for_next_month:
            if today.month == 12:
                target_month = 1
                target_year = today.year + 1
            else:
                target_month = today.month + 1
                target_year = today.year
        else:
            target_month = today.month
            target_year = today.year

    # Skip DDL work if this year-month was already initialized in this process
    cache_key = (target_year, target_month)
    if cache_key in _INITIALIZED_MONTHS:
        return

    month_str = f"{target_month:02d}"
    
    # Build monthly table names for the resolved year and month
    attendance_table = f"attendance_{target_year}_{month_str}"
    regularization_table = f"regularization_{target_year}_{month_str}"
    tasks_table = f"tasks_{target_year}_{month_str}"
    leave_table = f"leave_{target_year}_{month_str}"

    # SQL column definitions for each monthly table
    schemas = {
        attendance_table: """
            id SERIAL PRIMARY KEY,
            emp_code VARCHAR(50) NOT NULL,
            date DATE NOT NULL,
            punch_in_time TIMESTAMP,
            punch_out_time TIMESTAMP,
            punch_in_location TEXT,
            punch_out_location TEXT,
            punch_in_image TEXT,
            punch_out_image TEXT,
            punch_in_latitude FLOAT,
            punch_in_longitude FLOAT,
            punch_in_accuracy FLOAT,
            punch_out_latitude FLOAT,
            punch_out_longitude FLOAT,
            punch_out_accuracy FLOAT,
            hours_completed FLOAT,
            status VARCHAR(20),
            remark TEXT,
            first_punch_out_time TIMESTAMP,
            correction_status VARCHAR(50) DEFAULT 'NONE',
            work_mode VARCHAR(50) DEFAULT 'OFFICE',
            client_site_id INTEGER,
            client_site_name VARCHAR(150)
        """,
        regularization_table: """
            id SERIAL PRIMARY KEY,
            emp_code VARCHAR(50) NOT NULL,
            target_date DATE NOT NULL,
            issued_for_in_time TIMESTAMP,
            issued_for_out_time TIMESTAMP,
            status VARCHAR(50) DEFAULT 'PENDING_MANAGER',
            overall_status VARCHAR(50) DEFAULT 'PENDING_MANAGER',
            manager_status VARCHAR(50) DEFAULT 'PENDING',
            admin_status VARCHAR(50) DEFAULT 'PENDING',
            comment TEXT,
            employee_id VARCHAR(50),
            employee_name VARCHAR(150),
            manager_id VARCHAR(50),
            manager_name VARCHAR(150),
            approval_level INTEGER DEFAULT 1,
            manager_action VARCHAR(50),
            manager_reviewed_by VARCHAR(150),
            manager_reviewed_at TIMESTAMP,
            manager_comment TEXT,
            manager_rejection_reason TEXT,
            admin_action VARCHAR(50),
            admin_reviewed_by VARCHAR(150),
            admin_reviewed_at TIMESTAMP,
            admin_comment TEXT,
            admin_rejection_reason TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        """,
        tasks_table: """
            id SERIAL PRIMARY KEY,
            emp_code VARCHAR(50) NOT NULL,
            task_date DATE NOT NULL,
            task_description TEXT NOT NULL,
            hours_spent NUMERIC(5,2),
            status VARCHAR(20),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        """,
        leave_table: """
            id SERIAL PRIMARY KEY,
            emp_code VARCHAR(50) NOT NULL,
            category VARCHAR(50) NOT NULL,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            total_days FLOAT NOT NULL,
            reason TEXT NOT NULL,
            has_half_days BOOLEAN DEFAULT FALSE,
            half_day_details TEXT,
            status VARCHAR(50) DEFAULT 'PENDING_MANAGER',
            overall_status VARCHAR(50) DEFAULT 'PENDING_MANAGER',
            manager_status VARCHAR(50) DEFAULT 'PENDING',
            admin_status VARCHAR(50) DEFAULT 'PENDING',
            manager_reviewed_by VARCHAR(150),
            manager_reviewed_at TIMESTAMP,
            manager_comment TEXT,
            manager_rejection_reason TEXT,
            admin_reviewed_by VARCHAR(150),
            admin_reviewed_at TIMESTAMP,
            admin_comment TEXT,
            admin_rejection_reason TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            employee_name VARCHAR(150),
            manager_id VARCHAR(50),
            manager_name VARCHAR(150),
            approval_level INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        """
    }

    # Create monthly tables, add indexes, and run one-time attendance column migration
    try:
        is_sqlite = str(engine.url).startswith("sqlite")
        with engine.begin() as conn:
            # Create each monthly table, converting SERIAL to SQLite autoincrement when needed
            for table_name, schema in schemas.items():
                target_schema = schema
                if is_sqlite:
                    target_schema = target_schema.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
                query = text(f"CREATE TABLE IF NOT EXISTS {table_name} ({target_schema});")
                conn.execute(query)
                print(f"✅ Successfully verified/created table: {table_name}")

            # Create unique and lookup indexes on the newly ensured monthly tables
            try:
                conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{attendance_table}_emp_date ON {attendance_table} (emp_code, date);"))
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{attendance_table}_date ON {attendance_table} (date);"))
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{regularization_table}_emp_d ON {regularization_table} (emp_code, target_date);"))
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{leave_table}_emp_sd ON {leave_table} (emp_code, start_date);"))
            except Exception:
                pass

            # Backfill missing columns across older monthly attendance tables once per process
            global _GLOBAL_SETUP_DONE
            if not _GLOBAL_SETUP_DONE:
                _GLOBAL_SETUP_DONE = True
                _migrate_attendance_columns(conn, is_sqlite)

        _INITIALIZED_MONTHS.add(cache_key)
    except Exception as e:
        print(f"❌ Error creating monthly tables: {e}")

    # Verify the shared `organization_calendar` table once per process
    global _CALENDAR_CHECKED
    if not _CALENDAR_CHECKED:
        _CALENDAR_CHECKED = True
        _ensure_org_calendar_table()


# Purpose: Create the `organization_calendar` table if it does not exist yet.
# Inputs: None.
# Outputs: None (creates `organization_calendar` in SQLite or PostgreSQL).
def _ensure_org_calendar_table():
    """Creates the organization_calendar table if it doesn't exist yet."""
    # PostgreSQL DDL for organization calendar entries
    ddl = """
        CREATE TABLE IF NOT EXISTS organization_calendar (
            id SERIAL PRIMARY KEY,
            date DATE NOT NULL,
            status VARCHAR(50) NOT NULL DEFAULT 'WORKING_DAY',
            holiday_name VARCHAR(200),
            description VARCHAR(500),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_org_calendar_date UNIQUE (date)
        );
    """
    # SQLite DDL using INTEGER PRIMARY KEY AUTOINCREMENT
    ddl_sqlite = """
        CREATE TABLE IF NOT EXISTS organization_calendar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date DATE NOT NULL UNIQUE,
            status VARCHAR(50) NOT NULL DEFAULT 'WORKING_DAY',
            holiday_name VARCHAR(200),
            description VARCHAR(500),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """
    # Execute the dialect-appropriate table creation query
    try:
        is_sqlite = str(engine.url).startswith("sqlite")
        with engine.begin() as conn:
            conn.execute(text(ddl_sqlite if is_sqlite else ddl))
        print("✅ organization_calendar table verified/created.")
    except Exception as e:
        print(f"⚠️  Could not create organization_calendar table: {e}")



# Purpose: Add missing GPS, punch-out correction, and work-mode columns to all `attendance_YYYY_MM` tables.
# Inputs: `conn` (active SQLAlchemy connection), `is_sqlite` (bool dialect flag).
# Outputs: None (alters existing monthly attendance tables in place).
def _migrate_attendance_columns(conn, is_sqlite: bool):
    """Safely adds missing coordinate, correction, and work mode columns to all attendance_YYYY_MM tables."""
    # Columns that older monthly attendance tables may be missing
    new_cols = [
        ("punch_in_latitude", "FLOAT"),
        ("punch_in_longitude", "FLOAT"),
        ("punch_in_accuracy", "FLOAT"),
        ("punch_out_latitude", "FLOAT"),
        ("punch_out_longitude", "FLOAT"),
        ("punch_out_accuracy", "FLOAT"),
        ("first_punch_out_time", "TIMESTAMP"),
        ("correction_status", "VARCHAR(50) DEFAULT 'NONE'"),
        ("work_mode", "VARCHAR(50) DEFAULT 'OFFICE'"),
        ("client_site_id", "INTEGER"),
        ("client_site_name", "VARCHAR(150)"),
    ]

    # Match only `attendance_YYYY_MM` monthly tables (skip settings/unrelated tables)
    monthly_pattern = re.compile(r"^attendance_\d{4}_\d{2}$")

    # Inspect existing columns per table and add any missing ones
    try:
        if is_sqlite:
            tables_res = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'attendance_%'")).fetchall()
            existing_tables = [r[0] for r in tables_res if monthly_pattern.match(r[0])]
            for tbl in existing_tables:
                col_res = conn.execute(text(f"PRAGMA table_info({tbl})")).fetchall()
                col_names = {c[1] for c in col_res}
                for col_name, col_type in new_cols:
                    if col_name not in col_names:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_type}"))
                        print(f"✅ Added {col_name} to {tbl}")
        else:
            tables_res = conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name LIKE 'attendance_%'")).fetchall()
            existing_tables = [r[0] for r in tables_res if monthly_pattern.match(r[0])]
            for tbl in existing_tables:
                for col_name, col_type in new_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS {col_name} {col_type}"))
                    except Exception:
                        pass
    except Exception as exc:
        print(f"⚠️ Error migrating attendance columns: {exc}")

# Schedule automatic creation of next month's tables on the 25th of every month at 02:00
scheduler = BackgroundScheduler()

scheduler.add_job(
    create_monthly_tables,
    'cron',
    day=25,
    hour=2,
    kwargs={'for_next_month': True},
    id="monthly_table_creator"
)