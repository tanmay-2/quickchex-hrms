# ==============================================================================
# QUICKCHEX HRMS BACKEND - SCRATCH_GEN_TOKEN.PY
# Path: Attendance-portal/backend/scratch_gen_token.py
# Purpose: Helper script that mints sample JWT access tokens and frontend user JSON payloads for an employee and a manager from profile_master.
# Connects to: .env (DATABASE_URL), app/core/security.py (create_access_token), and PostgreSQL table profile_master.
# ==============================================================================

# Import os and json for reading DATABASE_URL and printing serialized user JSON objects.
import os, json
# Load environment variables from .env so DATABASE_URL is available.
from dotenv import load_dotenv
load_dotenv()
# Import SQLAlchemy engine/text helpers and JWT token creator from app/core/security.py.
from sqlalchemy import create_engine, text
from app.core.security import create_access_token

# Connect to the configured database in .env.
engine = create_engine(os.getenv('DATABASE_URL'))
conn = engine.connect()

# Fetch one employee account and one manager account to print test login tokens for each role.
for role_target in ['employee', 'manager']:
    # Query the first matching profile row for the current role.
    row = conn.execute(text("SELECT * FROM profile_master WHERE role=:r LIMIT 1"), {"r": role_target}).mappings().first()
    if row:
        # Build a signed JWT access token matching the claims expected by auth dependencies.
        token = create_access_token({'sub': row['email'], 'role': row['role'], 'emp_code': row['emp_code']})
        # Combine first and last name, falling back to emp_code if names are empty.
        name = f"{row['first_name'] or ''} {row['last_name'] or ''}".strip() or row['emp_code']
        # Format user metadata to match what the frontend stores alongside the token.
        u = {
            'id': row['id'],
            'emp_code': row['emp_code'],
            'name': name,
            'email': row['email'],
            'role': row['role'],
            'designation': row.get('designation') or ('Manager' if role_target == 'manager' else 'Employee'),
            'profile_image': row.get('profile_image') or ''
        }
        # Print the role banner, bearer token, and serialized user object for manual API testing.
        print(f"=== {role_target.upper()} ===")
        print("TOKEN:", token)
        print("USER_JSON:", json.dumps(u))
