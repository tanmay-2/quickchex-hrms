# ==============================================================================
# Database initialization: creates tables, ensures indexes/columns, and runs migrations.
# Connected modules/tables: app.db.session, app.db.base, app.models.*,
#   payroll_records, payslips, payroll_profiles, payroll_runs, tickets,
#   app.db.migrate_policy_metadata, app.db.migrate_notifications.
# ==============================================================================

# SQLAlchemy text helper, database engine, and shared declarative Base
from sqlalchemy import text
from app.db.session import engine
from app.db.base import Base

# Import all ORM models so SQLAlchemy registers their metadata before create_all runs
from app.models.user import User
from app.models.attendance import Attendance
from app.models.role import Role
from app.models.otp import OTP
from app.models.regularization import Regularization
# Location model import is intentionally disabled
# from app.models.location import Location
from app.models.task_model import DailyTask
from app.models.monthly_sheet_model import MonthlySheet
from app.models.profile_model import Profile
from app.models.leave import LeaveRequest, LeaveBalance, Holiday
from app.models.document import EmployeeDocument
from app.models.policy_model import Policy
from app.models.ticket_model import Ticket
from app.models.payroll_model import PayrollProfile, Payslip, PayrollSetting, PayrollRun, InternConversionRecord, PayrollRecord
from app.models.work_location import ClientSite, AttendanceSettings, EmployeeWorkModeAssignment
from app.models.notification_model import Notification

# Unique index definitions (table, index name, columns) needed for ON CONFLICT upserts
PAYROLL_UNIQUE_INDEXES = [
    ("payroll_records", "uq_payroll_records_emp_month_year", ("emp_code", "month", "year")),
    ("payslips", "uq_payslips_emp_month_year", ("emp_code", "month", "year")),
    ("payroll_profiles", "uq_payroll_profiles_emp_code", ("emp_code",)),
    ("payroll_runs", "uq_payroll_runs_month_year", ("month", "year")),
]


# Purpose: Deduplicate payroll rows and ensure required unique indexes exist.
# Inputs: None (uses global engine and PAYROLL_UNIQUE_INDEXES).
# Outputs: None (updates payroll tables and indexes in place).
def ensure_payroll_unique_indexes():
    """Deduplicates payroll tables (keeping latest id) and ensures unique indexes exist for ON CONFLICT upserts."""
    # Process each payroll table in its own transaction so one failure does not block others
    for table_name, index_name, cols in PAYROLL_UNIQUE_INDEXES:
        cols_csv = ", ".join(cols)
        try:
            # Remove older duplicate rows keeping the highest id, then create the unique index
            with engine.begin() as conn:
                conn.execute(text(f"""
                    DELETE FROM {table_name}
                    WHERE id IS NOT NULL
                      AND id NOT IN (
                          SELECT MAX(id)
                          FROM {table_name}
                          WHERE id IS NOT NULL
                          GROUP BY {cols_csv}
                      );
                """))
                conn.execute(text(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {table_name} ({cols_csv});"
                ))
        except Exception as exc:
            print(f"⚠️ Could not verify unique index {index_name} on {table_name}: {exc}")


# Purpose: Add missing category, attachment, and closure columns to the tickets table.
# Inputs: None (uses global engine).
# Outputs: None (alters the tickets table if needed).
def ensure_ticket_columns():
    """Adds ticket attachment, category, and closure reason columns safely if missing."""
    # DDL statements to safely add optional columns to existing tickets tables
    alters = [
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS category VARCHAR;",
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS attachment_name VARCHAR;",
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS attachment_path VARCHAR;",
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS close_reason TEXT;",
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS closed_by VARCHAR;",
        "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ;",
    ]
    # Run all ALTER TABLE statements inside a single transaction
    try:
        with engine.begin() as conn:
            for ddl in alters:
                conn.execute(text(ddl))
    except Exception as exc:
        print(f"⚠️ Could not verify ticket table columns: {exc}")


# Purpose: Initialize all database tables and apply startup schema migrations.
# Inputs: None.
# Outputs: None (creates tables, indexes, and missing columns in the database).
def init_db():
    """
    Creates all tables in the database based on the imported models.
    """
    # Create all tables registered on Base.metadata and ensure payroll/ticket schema updates
    Base.metadata.create_all(bind=engine)
    ensure_payroll_unique_indexes()
    ensure_ticket_columns()
    # Run policy metadata and notification table migrations
    from app.db.migrate_policy_metadata import migrate_policy_metadata
    migrate_policy_metadata()
    from app.db.migrate_notifications import migrate_notification_table
    migrate_notification_table()
