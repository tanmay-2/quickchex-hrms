# ==============================================================================
# QUICKCHEX HRMS BACKEND - UPDATE_EMAIL.PY
# Path: Attendance-portal/backend/update_email.py
# Purpose: Safely update an employee's email in SQLite profile_master after checking that the old email exists and the new email does not conflict.
# Connects to: Legacy SQLite file app/attendance.db (table profile_master).
# ==============================================================================

# Import sqlite3 to query and update SQLite database records.
import sqlite3

# Target SQLite file path and the old/new email values to swap.
DB_PATH = "app/attendance.db"
OLD_EMAIL = "migdad.mirza@laesfera.co"
NEW_EMAIL = "migdad.m@laesfera.co"

# Connect to SQLite and create a cursor for running SQL queries.
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# Display matching current profile rows before modifying any record.
cur.execute("SELECT id, emp_code, first_name, last_name, email, role FROM profile_master WHERE lower(email) LIKE '%migdad%'")
rows = cur.fetchall()
print("Current migdad records:", rows)

# Check if old email exists (case-insensitive) and exit with status 1 if not found.
cur.execute("SELECT id, emp_code, email, role FROM profile_master WHERE lower(email) = lower(?)", (OLD_EMAIL,))
old = cur.fetchone()

if not old:
    print(f"ERROR: No record found with email '{OLD_EMAIL}'")
    conn.close()
    exit(1)

# Check whether new email is already assigned to another account so we do not create duplicates.
cur.execute("SELECT id FROM profile_master WHERE lower(email) = lower(?)", (NEW_EMAIL,))
conflict = cur.fetchone()
if conflict:
    print(f"ERROR: Email '{NEW_EMAIL}' already exists (id={conflict[0]}). No changes made.")
    conn.close()
    exit(1)

# Update the email column and commit the change to SQLite.
cur.execute("UPDATE profile_master SET email = ? WHERE lower(email) = lower(?)", (NEW_EMAIL, OLD_EMAIL))
conn.commit()
print(f"\nUpdated: {OLD_EMAIL} -> {NEW_EMAIL}")
print(f"Rows affected: {cur.rowcount}")

# Query back the updated row to confirm the change persisted cleanly.
cur.execute("SELECT id, emp_code, first_name, last_name, email, role FROM profile_master WHERE lower(email) = lower(?)", (NEW_EMAIL,))
updated = cur.fetchone()
print(f"\nVerified: {updated}")

# Close the SQLite database connection.
conn.close()
print("\nDone!")
