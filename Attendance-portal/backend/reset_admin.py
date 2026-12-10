# ==============================================================================
# QUICKCHEX HRMS BACKEND - RESET_ADMIN.PY
# Path: Attendance-portal/backend/reset_admin.py
# Purpose: Interactive CLI helper to list user accounts, promote an account to admin with the default password, or create a new admin user.
# Connects to: .env (DATABASE_URL), app/core/security.py (hash_password, verify_password), and PostgreSQL table profile_master.
# Primary Functions:
#   • list_accounts()
#   • reset_password()
# ==============================================================================

"""
Quickchex Attendance Portal - Admin Password Reset
==================================================
Place this file in:  Quickchex/Attendance-portal/backend/
Run it from that folder with the project's virtualenv active.

USAGE
-----
  Step 1 - see what accounts exist:
      python reset_admin.py

  Step 2 - reset the password for one account:
      python reset_admin.py your.email@company.com

  Step 3 (only if NO account exists at all):
      python reset_admin.py your.email@company.com --create

This uses the project's own hash_password() from app/core/security.py,
so the resulting hash is guaranteed compatible with login.
"""

# Import sys and os for CLI argument parsing, path resolution, and error exits.
import sys
import os

# Add the backend root directory to sys.path so app.* imports resolve.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import SQLAlchemy helpers to open connections and run SQL queries.
from sqlalchemy import create_engine, text
# Import dotenv loader to read DATABASE_URL from .env.
from dotenv import load_dotenv

# Use the project's OWN hashing function from app/core/security.py - never reimplement it.
from app.core.security import hash_password, verify_password

# Load variables from the local .env file.
load_dotenv()

# Default password and normalized admin role assigned during reset.
NEW_PASSWORD = "Welcome@123"   # <-- change here if you want a different password
ADMIN_ROLE   = "admin"       # lowercase: required by require_role(["admin"])

# Read DATABASE_URL from the environment and abort cleanly if it is missing.
DATABASE_URL = os.getenv("DATABASE_URL", "")
if not DATABASE_URL:
    sys.exit("ERROR: DATABASE_URL not found. Run this from the backend/ folder "
             "where the .env file lives.")

# Create a shared SQLAlchemy database engine for all CLI commands.
engine = create_engine(DATABASE_URL)


# Function: list_accounts
# Purpose: Print up to 50 accounts from profile_master with admin roles sorted first.
# Inputs: None (queries global engine).
# Outputs: None (writes formatted account table to stdout).
def list_accounts():
    """Show existing accounts so you can pick the right email."""
    # Query profile_master ordered with admin roles at the top.
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, emp_code, first_name, last_name, email, role, designation,
                   must_change_password
            FROM profile_master
            ORDER BY
                CASE WHEN lower(role) IN ('admin','superadmin','super admin')
                     THEN 0 ELSE 1 END,
                id
            LIMIT 50
        """)).mappings().all()

    # Handle an empty profile_master table by showing the --create command.
    if not rows:
        print("\n  No rows in profile_master - the table is empty.")
        print("  Create an admin with:")
        print("      python reset_admin.py your.email@company.com --create\n")
        return

    # Print formatted table headers and each employee row.
    print(f"\n  Found {len(rows)} account(s) in profile_master:\n")
    print(f"  {'ID':<5} {'EMP CODE':<12} {'EMAIL':<35} {'ROLE':<14} NAME")
    print("  " + "-" * 90)
    for r in rows:
        name = " ".join(filter(None, [r["first_name"], r["last_name"]])) or "-"
        print(f"  {r['id']:<5} {(r['emp_code'] or '-'):<12} "
              f"{(r['email'] or '-'):<35} {(r['role'] or '-'):<14} {name}")

    # Remind the operator how to invoke step 2 with an email address.
    print("\n  Pick the email you want, then run:")
    print("      python reset_admin.py <that-email>\n")


# Function: reset_password
# Purpose: Reset an existing user's password and role to admin, or optionally create a new admin account, then verify the stored hash.
# Inputs: email (str target email), create_if_missing (bool flag enabled by --create).
# Outputs: None (updates profile_master and prints login instructions).
def reset_password(email, create_if_missing=False):
    # Hash the target default password with the application's security helper.
    new_hash = hash_password(NEW_PASSWORD)

    # Sanity check before touching the database to ensure hash verification works.
    if not verify_password(NEW_PASSWORD, new_hash):
        sys.exit("ERROR: hash self-check failed. Aborting without changes.")

    # Open a transaction to look up, update, or insert the admin user.
    with engine.begin() as conn:
        # Look up the user by case-insensitive email match.
        existing = conn.execute(
            text("SELECT id, role, emp_code, designation FROM profile_master "
                 "WHERE lower(email) = lower(:e)"),
            {"e": email},
        ).mappings().first()

        # If found, update password_hash, force password reset, and promote role to admin.
        if existing:
            conn.execute(text("""
                UPDATE profile_master
                SET password_hash        = :h,
                    must_change_password = true,
                    role                 = :role
                WHERE lower(email) = lower(:e)
            """), {"h": new_hash, "role": ADMIN_ROLE, "e": email})

            print(f"\n  Password reset for: {email}")
            print(f"  Role set to '{ADMIN_ROLE}' (was '{existing['role']}')")
            print(f"  emp_code '{existing['emp_code']}' and designation "
                  f"'{existing['designation']}' left untouched.")

        # If not found and --create was passed, generate the next ADMxxx code and insert a new admin row.
        elif create_if_missing:
            emp_code = conn.execute(text("""
                SELECT 'ADM' || LPAD((COALESCE(MAX(id), 0) + 1)::text, 3, '0')
                FROM profile_master
            """)).scalar()

            conn.execute(text("""
                INSERT INTO profile_master
                    (emp_code, first_name, last_name, email, role,
                     designation, password_hash, must_change_password)
                VALUES
                    (:code, 'System', 'Administrator', :e, :role,
                     'Administrator', :h, true)
            """), {"code": emp_code, "e": email, "role": ADMIN_ROLE, "h": new_hash})

            print(f"\n  Created new admin account: {email} (emp_code {emp_code})")

        # Exit with instructions when email is missing and --create was not specified.
        else:
            sys.exit(f"\n  No account found with email '{email}'.\n"
                     f"  Run without arguments to list accounts, or add --create "
                     f"to make a new admin.\n")

    # Read back and verify against the app's own login logic
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT email, role, password_hash, must_change_password "
                 "FROM profile_master WHERE lower(email) = lower(:e)"),
            {"e": email},
        ).mappings().first()

    # Print verification results and OTP login instructions.
    print("\n  Verification (simulating the app's login check):")
    print(f"    verify_password('{NEW_PASSWORD}') -> "
          f"{verify_password(NEW_PASSWORD, row['password_hash'])}")
    print(f"    role in JWT                       -> '{row['role']}'")
    print(f"    must_change_password              -> {row['must_change_password']}")

    print("\n  LOG IN WITH:")
    print(f"    Email    : {row['email']}")
    print(f"    Password : {NEW_PASSWORD}")
    print("\n  NOTE: login is a 2-step flow. After submitting these credentials")
    print("  the app emails you a time-limited 6-digit OTP.")
    print("  Fixed or master OTP codes are not accepted.\n")


# Parse CLI flags and email argument when executed directly.
if __name__ == "__main__":
    # Collect positional arguments while keeping --create check separate.
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        list_accounts()
    else:
        reset_password(args[0], create_if_missing="--create" in sys.argv)
