# ==============================================================================
# QUICKCHEX HRMS BACKEND - INSPECT_PROFILES.PY
# Path: Attendance-portal/backend/inspect_profiles.py
# Purpose: Diagnostic CLI script that prints all employee profile rows and roles
#          from PostgreSQL/SQLite to verify directory and supervisor data.
# Connects to: app/db/session.py (engine) and the profile_master table.
# ==============================================================================

# Import the SQLAlchemy database engine configured in app/db/session.py
from app.db.session import engine
# Import SQL text helper to write an explicit read-only SELECT query
from sqlalchemy import text

# Open a read-only connection to the configured database
with engine.connect() as conn:
    # Fetch all employee profile rows ordered by primary key ID as dict-like mappings
    rows = conn.execute(text("SELECT id, emp_code, first_name, last_name, email, role, department, designation, reporting_supervisor FROM profile_master ORDER BY id")).mappings().all()
    # Print total employee count found in profile_master
    print(f"Total rows: {len(rows)}")
    # Loop over every profile row and print key identity, role, and supervisor fields
    for r in rows:
        print(f"ID={r['id']} | CODE={r['emp_code']} | EMAIL={r['email']} | NAME={r['first_name']} {r['last_name']} | ROLE={r['role']} | DESIG={r['designation']} | DEPT={r['department']} | SUP={r['reporting_supervisor']}")
