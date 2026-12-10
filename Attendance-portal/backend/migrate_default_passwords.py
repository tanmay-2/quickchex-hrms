# ==============================================================================
# QUICKCHEX HRMS BACKEND - MIGRATE_DEFAULT_PASSWORDS.PY
# Path: Attendance-portal/backend/migrate_default_passwords.py
# Purpose: Reset every account in profile_master to the default onboarding password and require a password change on next login.
# Connects to: .env (DATABASE_URL), app/core/security.py (hash_password, verify_password), and PostgreSQL table profile_master.
# Primary Functions:
#   • migrate_passwords()
# ==============================================================================

# Import os to read environment variables and build the backend root path.
import os
# Import sys to modify Python import paths and exit with an error message if setup fails.
import sys

# Ensure backend root is in sys.path so imports from app.* resolve when run directly.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import SQLAlchemy helpers to create a database connection and run raw SQL queries.
from sqlalchemy import create_engine, text
# Import dotenv loader so variables from the local .env file are available via os.getenv.
from dotenv import load_dotenv
# Import password hashing and verification helpers from app/core/security.py.
from app.core.security import hash_password, verify_password

# Load environment variables from the .env file into the process environment.
load_dotenv()

# Read the database connection string from DATABASE_URL, defaulting to an empty string if unset.
DATABASE_URL = os.getenv("DATABASE_URL", "")
# Stop execution immediately if no database URL is configured.
if not DATABASE_URL:
    sys.exit("ERROR: DATABASE_URL not found in .env")

# Temporary default password assigned to every account during migration.
DEFAULT_PASSWORD = "Welcome@123"

# Function: migrate_passwords
# Purpose: Hash the default password, update all profile_master records, and verify the update.
# Inputs: None (uses global DATABASE_URL and DEFAULT_PASSWORD).
# Outputs: None (updates the database in place and prints a verification summary).
def migrate_passwords():
    # Create a SQLAlchemy engine pointing at the target database.
    engine = create_engine(DATABASE_URL)
    # Hash the plain-text default password before storing it in the database.
    hashed_pwd = hash_password(DEFAULT_PASSWORD)

    # Sanity check password hashing to confirm verify_password matches the generated hash.
    if not verify_password(DEFAULT_PASSWORD, hashed_pwd):
        sys.exit("ERROR: Password hashing verification failed.")

    # Log the target database URL before starting the update transaction.
    print(f"Connecting to database: {DATABASE_URL}")
    # Open a transactional database connection that commits automatically if no errors occur.
    with engine.begin() as conn:
        # Check current count of rows in profile_master for audit output.
        count_before = conn.execute(text("SELECT COUNT(*) FROM profile_master")).scalar()
        print(f"Total accounts in profile_master: {count_before}")

        # Update all accounts with the new password hash and force a password reset at next login.
        result = conn.execute(
            text("""
                UPDATE profile_master
                SET password_hash = :h,
                    must_change_password = true
            """),
            {"h": hashed_pwd}
        )
        # Print how many employee rows were updated.
        print(f"Updated {result.rowcount} rows with default password and must_change_password = true")

    # Verify and display updated account flags in a fresh read-only connection.
    with engine.connect() as conn:
        # Fetch account summary columns ordered by row ID.
        rows = conn.execute(text("""
            SELECT id, emp_code, email, role, must_change_password
            FROM profile_master
            ORDER BY id
        """)).mappings().all()

        # Print each record so an operator can confirm every user was updated.
        print("\n--- Verified Profile Master Records ---")
        for r in rows:
            print(f"ID: {r['id']:<4} | EMP: {(r['emp_code'] or '-'):<8} | Role: {(r['role'] or '-'):<12} | Must Change: {r['must_change_password']} | Email: {r['email']}")

        # Check that every returned row has must_change_password set to True.
        all_ok = all(r['must_change_password'] is True for r in rows)
        if all_ok:
            print(f"\n[SUCCESS] All {len(rows)} accounts successfully configured with must_change_password = True!")
        else:
            print("\n[WARNING] Some accounts were not updated properly.")

# Run the migration only when this script is executed directly.
if __name__ == "__main__":
    migrate_passwords()
