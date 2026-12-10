# ==============================================================================
# QUICKCHEX HRMS BACKEND - ATTENDANCE_REPO.PY
# Path: Attendance-portal/backend/app/repositories/attendance_repo.py
# Purpose: Data access repository for recording attendance punch-ins, check-ins,
#          check-outs, and fetching an employee's attendance history.
# Connected Modules / Tables:
#   - app.models.attendance.Attendance (ORM model; note: currently marked __abstract__ = True)
#   - app.services.attendance_service (get_ist_now, get_ist_today IST time helpers)
# ==============================================================================

# Import SQLAlchemy session, Attendance model, date/time utilities, FastAPI exception, and IST helpers
from sqlalchemy.orm import Session
from app.models.attendance import Attendance
from datetime import datetime, date
from fastapi import HTTPException
from app.services.attendance_service import get_ist_now, get_ist_today

# Record today's IST punch-in time, location, and selfie file path for an employee.
# Inputs: db (SQLAlchemy Session), emp_code (str), location (str), file_path (str).
# Outputs: Dict {"status": "Punch In Successful"}, or raises HTTPException(400) if already punched in today.
def punch_in(db: Session, emp_code: str, location: str, file_path: str):
    # Resolve current IST date and naive datetime
    today_ist = get_ist_today()
    now_ist = get_ist_now().replace(tzinfo=None)

    # Look up an existing attendance row for this employee on today's IST date
    existing = db.query(Attendance).filter(
        Attendance.emp_code == str(emp_code),
        Attendance.date == today_ist
    ).first()

    # Prevent punching in more than once on the same day
    if existing and existing.punch_in_time:
        raise HTTPException(status_code=400, detail="Already punched in today")

    # Insert a new attendance row if none exists yet, otherwise populate the existing row
    if not existing:
        attendance = Attendance(
            emp_code=str(emp_code),
            date=today_ist,
            punch_in_time=now_ist,
            punch_in_location=location,
            punch_in_photo=file_path
        )
        db.add(attendance)
    else:
        existing.punch_in_time = now_ist
        existing.punch_in_location = location
        existing.punch_in_photo = file_path

    # Persist the punch-in record and return confirmation
    db.commit()
    return {"status": "Punch In Successful"}

# Create a new attendance entry for today's IST date without punch timestamps yet.
# Inputs: db (SQLAlchemy Session), emp_code (str).
# Outputs: Newly created and refreshed Attendance model instance.
def create_check_in(db: Session, emp_code: str):
    # Initialize an Attendance row for today's IST date
    today_ist = get_ist_today()
    attendance = Attendance(
        emp_code=str(emp_code),
        date=today_ist
    )
    # Save and refresh the new record so generated fields are populated
    db.add(attendance)
    db.commit()
    db.refresh(attendance)
    return attendance

# Update an existing attendance record with the current IST check-out timestamp.
# Inputs: db (SQLAlchemy Session), attendance (Attendance instance to update).
# Outputs: Updated and refreshed Attendance model instance.
def update_check_out(db: Session, attendance: Attendance):
    # Set check_out to the current naive IST time and persist the change
    now_ist = get_ist_now().replace(tzinfo=None)
    attendance.check_out = now_ist
    db.commit()
    db.refresh(attendance)
    return attendance

# Retrieve all attendance records belonging to a specific employee code.
# Inputs: db (SQLAlchemy Session), emp_code (str).
# Outputs: List of Attendance model instances for the employee.
def get_user_attendance(db: Session, emp_code: str):
    # Query all attendance rows matching the employee code
    return db.query(Attendance).filter(
        Attendance.emp_code == str(emp_code)
    ).all()