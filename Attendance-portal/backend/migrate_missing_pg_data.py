# ==============================================================================
# QUICKCHEX HRMS BACKEND - MIGRATE_MISSING_PG_DATA.PY
# Path: Attendance-portal/backend/migrate_missing_pg_data.py
# Purpose: Copy missing setup, payroll, and holiday tables from local SQLite into PostgreSQL if those PostgreSQL tables are empty.
# Connects to: app/attendance.db (SQLite source) and app/db/session.py (PostgreSQL engine).
# ==============================================================================

# Import sqlite3 to read legacy tables from the local attendance.db file.
import sqlite3
# Import os to build and check file paths on disk.
import os
# Import text from SQLAlchemy to run parameterized SQL queries on PostgreSQL.
from sqlalchemy import text
# Import the configured PostgreSQL SQLAlchemy engine from app/db/session.py.
from app.db.session import engine

# Build the path to the legacy SQLite database inside app/attendance.db.
s_path = os.path.join(os.path.dirname(__file__), "app", "attendance.db")
# Exit early without error if no local SQLite file exists to copy from.
if not os.path.exists(s_path):
    print("No SQLite database found at:", s_path)
    exit(0)

# Open a connection to the SQLite database file.
s_conn = sqlite3.connect(s_path)
# Return SQLite rows as dictionary-like Row objects so columns can be accessed by name.
s_conn.row_factory = sqlite3.Row
# Create a cursor for running SQLite SELECT queries.
s_cur = s_conn.cursor()

# Run all PostgreSQL inserts inside a single atomic transaction.
with engine.begin() as pg_conn:
    # 1. client_sites: migrate only when the PostgreSQL table currently has zero rows.
    existing_sites = pg_conn.execute(text("SELECT count(*) FROM client_sites")).scalar()
    if existing_sites == 0:
        # Read all saved client geofence sites from SQLite.
        rows = s_cur.execute("SELECT * FROM client_sites").fetchall()
        # Insert each client site into PostgreSQL, converting integer flags to booleans.
        for r in rows:
            d = dict(r)
            pg_conn.execute(text("""
                INSERT INTO client_sites (id, name, client_name, address, latitude, longitude, allowed_radius, is_active, created_at, updated_at)
                VALUES (:id, :name, :client_name, :address, :latitude, :longitude, :allowed_radius, :is_active, :created_at, :updated_at)
                ON CONFLICT (id) DO NOTHING
            """), {
                "id": d["id"],
                "name": d["name"],
                "client_name": d.get("client_name"),
                "address": d.get("address"),
                "latitude": d["latitude"],
                "longitude": d["longitude"],
                "allowed_radius": d.get("allowed_radius", 200.0),
                "is_active": bool(d.get("is_active", 1)),
                "created_at": d.get("created_at"),
                "updated_at": d.get("updated_at")
            })
        # Reset PostgreSQL ID sequence so future inserts do not collide with migrated IDs.
        pg_conn.execute(text("SELECT setval(pg_get_serial_sequence('client_sites', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM client_sites"))
        print(f"Migrated {len(rows)} client_sites to PostgreSQL")

    # 2. attendance_settings: migrate global office geofence and WFH rules if empty.
    existing_settings = pg_conn.execute(text("SELECT count(*) FROM attendance_settings")).scalar()
    if existing_settings == 0:
        # Fetch settings rows from SQLite.
        rows = s_cur.execute("SELECT * FROM attendance_settings").fetchall()
        # Insert each settings row with default office coordinates and WFH flags as fallbacks.
        for r in rows:
            d = dict(r)
            pg_conn.execute(text("""
                INSERT INTO attendance_settings (id, office_name, office_address, office_latitude, office_longitude, office_radius, enforce_geofence, wfh_enabled, wfh_requires_approval, wfh_requires_location, wfh_requires_camera, allowed_work_modes, updated_at)
                VALUES (:id, :office_name, :office_address, :office_latitude, :office_longitude, :office_radius, :enforce_geofence, :wfh_enabled, :wfh_requires_approval, :wfh_requires_location, :wfh_requires_camera, :allowed_work_modes, :updated_at)
                ON CONFLICT (id) DO NOTHING
            """), {
                "id": d["id"],
                "office_name": d.get("office_name", "LA ESFERA Head Office"),
                "office_address": d.get("office_address", "Mumbai, Maharashtra, India"),
                "office_latitude": d.get("office_latitude", 19.1232),
                "office_longitude": d.get("office_longitude", 72.9284),
                "office_radius": d.get("office_radius", 250.0),
                "enforce_geofence": bool(d.get("enforce_geofence", 0)),
                "wfh_enabled": bool(d.get("wfh_enabled", 1)),
                "wfh_requires_approval": bool(d.get("wfh_requires_approval", 0)),
                "wfh_requires_location": bool(d.get("wfh_requires_location", 1)),
                "wfh_requires_camera": bool(d.get("wfh_requires_camera", 1)),
                "allowed_work_modes": str(d.get("allowed_work_modes", '["OFFICE","WFH","CLIENT_SITE"]')),
                "updated_at": d.get("updated_at")
            })
        # Sync the attendance_settings serial ID sequence to the highest migrated ID.
        pg_conn.execute(text("SELECT setval(pg_get_serial_sequence('attendance_settings', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM attendance_settings"))
        print(f"Migrated {len(rows)} attendance_settings to PostgreSQL")

    # 3. payroll_profiles: migrate employee salary structures if empty in PostgreSQL.
    existing_payroll = pg_conn.execute(text("SELECT count(*) FROM payroll_profiles")).scalar()
    if existing_payroll == 0:
        # Fetch all salary structure profiles from SQLite.
        rows = s_cur.execute("SELECT * FROM payroll_profiles").fetchall()
        # Copy each salary profile row into PostgreSQL, skipping duplicates on ID conflict.
        for r in rows:
            d = dict(r)
            pg_conn.execute(text("""
                INSERT INTO payroll_profiles (id, emp_code, basic_salary, hra, special_allowance, gross_salary, pf_deduction, pt_deduction, other_deductions, net_salary, employer_pf, employer_contributions, ctc, pay_frequency, status, created_at, updated_at)
                VALUES (:id, :emp_code, :basic_salary, :hra, :special_allowance, :gross_salary, :pf_deduction, :pt_deduction, :other_deductions, :net_salary, :employer_pf, :employer_contributions, :ctc, :pay_frequency, :status, :created_at, :updated_at)
                ON CONFLICT (id) DO NOTHING
            """), {
                "id": d["id"],
                "emp_code": d["emp_code"],
                "basic_salary": d.get("basic_salary", 0.0),
                "hra": d.get("hra", 0.0),
                "special_allowance": d.get("special_allowance", 0.0),
                "gross_salary": d.get("gross_salary", 0.0),
                "pf_deduction": d.get("pf_deduction", 0.0),
                "pt_deduction": d.get("pt_deduction", 200.0),
                "other_deductions": d.get("other_deductions", 0.0),
                "net_salary": d.get("net_salary", 0.0),
                "employer_pf": d.get("employer_pf", 0.0),
                "employer_contributions": d.get("employer_contributions", 0.0),
                "ctc": d.get("ctc", 0.0),
                "pay_frequency": d.get("pay_frequency", "Monthly"),
                "status": d.get("status", "Configured"),
                "created_at": d.get("created_at"),
                "updated_at": d.get("updated_at")
            })
        # Sync the payroll_profiles serial ID sequence after migration.
        pg_conn.execute(text("SELECT setval(pg_get_serial_sequence('payroll_profiles', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM payroll_profiles"))
        print(f"Migrated {len(rows)} payroll_profiles to PostgreSQL")

    # 4. payslips: migrate generated monthly payslip records if empty in PostgreSQL.
    existing_payslips = pg_conn.execute(text("SELECT count(*) FROM payslips")).scalar()
    if existing_payslips == 0:
        # Read all payslip records from SQLite.
        rows = s_cur.execute("SELECT * FROM payslips").fetchall()
        # Insert each payslip into PostgreSQL while keeping original primary key IDs.
        for r in rows:
            d = dict(r)
            pg_conn.execute(text("""
                INSERT INTO payslips (id, emp_code, employee_name, month, year, financial_year, basic_salary, hra, special_allowance, gross_earnings, pf_deduction, pt_deduction, total_deductions, net_salary, employer_pf, employer_contributions, ctc, total_days, paid_days, status, created_at)
                VALUES (:id, :emp_code, :employee_name, :month, :year, :financial_year, :basic_salary, :hra, :special_allowance, :gross_earnings, :pf_deduction, :pt_deduction, :total_deductions, :net_salary, :employer_pf, :employer_contributions, :ctc, :total_days, :paid_days, :status, :created_at)
                ON CONFLICT (id) DO NOTHING
            """), {
                "id": d["id"],
                "emp_code": d["emp_code"],
                "employee_name": d.get("employee_name"),
                "month": d["month"],
                "year": d["year"],
                "financial_year": d.get("financial_year", "2026-2027"),
                "basic_salary": d.get("basic_salary", 0.0),
                "hra": d.get("hra", 0.0),
                "special_allowance": d.get("special_allowance", 0.0),
                "gross_earnings": d.get("gross_earnings", 0.0),
                "pf_deduction": d.get("pf_deduction", 0.0),
                "pt_deduction": d.get("pt_deduction", 200.0),
                "total_deductions": d.get("total_deductions", 0.0),
                "net_salary": d.get("net_salary", 0.0),
                "employer_pf": d.get("employer_pf", 0.0),
                "employer_contributions": d.get("employer_contributions", 0.0),
                "ctc": d.get("ctc", 0.0),
                "total_days": d.get("total_days", 30),
                "paid_days": d.get("paid_days", 30),
                "status": d.get("status", "Paid"),
                "created_at": d.get("created_at")
            })
        # Sync the payslips serial ID sequence after migration.
        pg_conn.execute(text("SELECT setval(pg_get_serial_sequence('payslips', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM payslips"))
        print(f"Migrated {len(rows)} payslips to PostgreSQL")

    # 5. holidays: insert default 2026 Indian holidays when the holidays table is empty.
    existing_holidays = pg_conn.execute(text("SELECT count(*) FROM holidays")).scalar()
    if existing_holidays == 0:
        # List of baseline holidays with ID, name, date, weekday, category, and status.
        default_holidays = [
            (1, "Republic Day", "2026-01-26", "Monday", "National", "Active"),
            (2, "Holi", "2026-03-14", "Saturday", "Gazetted", "Active"),
            (3, "Independence Day", "2026-08-15", "Saturday", "National", "Active"),
            (4, "Gandhi Jayanti", "2026-10-02", "Friday", "National", "Active"),
            (5, "Diwali", "2026-11-08", "Sunday", "Gazetted", "Active"),
            (6, "Christmas", "2026-12-25", "Friday", "Gazetted", "Active")
        ]
        # Insert each default holiday record into PostgreSQL.
        for hid, name, hdate, dow, htype, stat in default_holidays:
            pg_conn.execute(text("""
                INSERT INTO holidays (id, name, holiday_date, day_of_week, type, status)
                VALUES (:id, :name, :hdate, :dow, :type, :status)
                ON CONFLICT (id) DO NOTHING
            """), {"id": hid, "name": name, "hdate": hdate, "dow": dow, "type": htype, "status": stat})
        # Sync the holidays serial ID sequence after seeding.
        pg_conn.execute(text("SELECT setval(pg_get_serial_sequence('holidays', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM holidays"))
        print(f"Populated {len(default_holidays)} holidays in PostgreSQL")

# Report completion after the transaction commits.
print("Migration check and sync completed successfully.")
