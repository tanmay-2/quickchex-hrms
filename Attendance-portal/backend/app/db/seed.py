# Seeds initial admin, manager, and employee accounts and ensures leave balances exist.
# Connected to: `app.db.init_db`, `app.db.session.SessionLocal`, `app.core.security.hash_password`,
# `app.models.profile_model.Profile` (`profiles` table), and `app.models.leave.LeaveBalance` (`leave_balances` table).

# Configure UTF-8 console output so log messages work on Windows terminals
import sys
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

# Database session, schema initializer, ORM model, and password hashing helper
from app.models.profile_model import Profile
from app.db.session import SessionLocal
from app.db.init_db import init_db
from app.core.security import hash_password


# Purpose: Initialize tables, create missing seed accounts, backfill passwords, and ensure leave balances.
# Inputs: None.
# Outputs: None (persists changes to the database and logs summary messages).
def seed_data():
    # Ensure database tables exist and open a session
    init_db()
    db = SessionLocal()
    try:
        # Hash the default initial password shared by newly seeded accounts
        default_password = "Welcome@123"
        hashed_pwd = hash_password(default_password)

        # Default organization accounts to create if not already present
        seed_users = [
            {
                "emp_code": "ADM001",
                "first_name": "Aaquib",
                "last_name": "Khan",
                "email": "aaquib.k@laesfera.co",
                "role": "admin",
                "designation": "Administrator",
                "department": "Administration",
                "branch_location": "Mumbai, IN",
            },
            {
                "emp_code": "ADM002",
                "first_name": "Migdad",
                "last_name": "Mirza",
                "email": "migdad.m@laesfera.co",
                "role": "admin",
                "designation": "Operations Director",
                "department": "Operations",
                "branch_location": "Mumbai, IN",
            },
            {
                "emp_code": "ADM003",
                "first_name": "Janhavi",
                "last_name": "Samant",
                "email": "janhavi.s@laesfera.co",
                "role": "admin",
                "designation": "Administrator",
                "department": "Administration",
                "branch_location": "Mumbai, IN",
                "mobile_no": "+91 98765 12345",
            },
            {
                "emp_code": "LE249",
                "first_name": "Payal",
                "last_name": "Mishra",
                "email": "payal.m@laesfera.co",
                "role": "employee",
                "designation": "Operations Executive",
                "department": "Operations",
                "branch_location": "Mumbai, IN",
                "reporting_supervisor": "ADM003",
                "mobile_no": "+91 98765 43249",
            },
            {
                "emp_code": "MGR001",
                "first_name": "Kevin",
                "last_name": "John",
                "email": "kevin.john@laesfera.co",
                "role": "manager",
                "designation": "Manager",
                "department": "Operations",
                "branch_location": "Mumbai, IN",
                "mobile_no": "+91 98765 43210",
            },
            {
                "emp_code": "EMP001",
                "first_name": "Aaquib",
                "last_name": "Khan",
                "email": "aquib@company.com",
                "role": "employee",
                "designation": "UI/UX / WordPress Developer",
                "department": "Operations",
                "branch_location": "Mumbai, IN",
                "reporting_supervisor": "MGR001",
                "mobile_no": "+91 91234 56789",
            },
            {
                "emp_code": "EMP002",
                "first_name": "Janhavi",
                "last_name": "Shah",
                "email": "jahnvi@company.com",
                "role": "admin",
                "designation": "Administrator",
                "department": "Administration",
                "branch_location": "Mumbai, IN",
                "mobile_no": "+91 98765 12345",
            },
            {
                "emp_code": "EMP003",
                "first_name": "Payal",
                "last_name": "Kaur",
                "email": "payal@company.com",
                "role": "employee",
                "designation": "Operations Executive",
                "department": "Operations",
                "branch_location": "Mumbai, IN",
                "reporting_supervisor": "ADM003",
                "mobile_no": "+91 98765 43210",
            },
        ]


        # Insert missing seed profiles or initialize password hashes for existing ones
        for u in seed_users:
            profile = db.query(Profile).filter(Profile.emp_code == u["emp_code"]).first()
            if not profile:
                profile = db.query(Profile).filter(Profile.email == u["email"]).first()

            user_pwd = hashed_pwd

            if profile:
                # Never overwrite admin- or user-edited fields; only fill an empty password hash
                if not profile.password_hash:
                    profile.password_hash = user_pwd
                    profile.must_change_password = True
                    db.commit()
            else:
                new_profile = Profile(
                    emp_code=u["emp_code"],
                    first_name=u["first_name"],
                    last_name=u["last_name"],
                    email=u["email"],
                    role=u["role"],
                    designation=u["designation"],
                    branch_location=u.get("branch_location", "Mumbai, IN"),
                    reporting_supervisor=u.get("reporting_supervisor"),
                    mobile_no=u.get("mobile_no", "+91 99999 99999"),
                    password_hash=user_pwd,
                    must_change_password=True
                )
                db.add(new_profile)
                db.commit()
                print(f"[OK] Created seed account: {u['first_name']} {u['last_name']} ({u['email']}) as {u['role']}")

        # Backfill a default password hash for any existing profile missing one
        all_profiles = db.query(Profile).all()
        for p in all_profiles:
            if not p.password_hash:
                p.password_hash = hashed_pwd
                p.must_change_password = True

        # Create a default LeaveBalance record (21 allowed leaves) for profiles without one
        from app.models.leave import LeaveBalance
        for p in all_profiles:
            if p.emp_code:
                bal = db.query(LeaveBalance).filter(LeaveBalance.emp_code == p.emp_code).first()
                if not bal:
                    db.add(LeaveBalance(emp_code=p.emp_code, allowed_leaves=21.0, used_leaves=0.0))

        # Persist password backfills and new leave balances
        db.commit()
        print("[OK] Employee accounts verified.")

    # Roll back uncommitted changes on failure so startup stays safe
    except Exception as exc:
        db.rollback()
        print("[WARN] Seed failed:", exc)
    # Always close the database session
    finally:
        db.close()