# ==============================================================================
# QUICKCHEX HRMS BACKEND - ATTENDANCE_TASK.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/attendance_task.py
# Purpose: Nightly IST background job (and manual trigger endpoint) that marks employees without punch records for yesterday as Holiday, Week Off, Approved Leave, or Absent.
# Connects to: app/main.py (APScheduler midnight cron), app/db/session.py (SessionLocal), app/services/attendance_service.py (get_ist_today), and tables organization_calendar / attendance_YYYY_MM / leave_*.
# Primary Functions:
#   • get_monthly_table_name(), is_week_off(), run_daily_absent_check()
#   • router.post('/trigger-absent-check') -> manual_absent_check()
# ==============================================================================

# Import FastAPI router, SQLAlchemy helpers, and datetime utilities.
from fastapi import APIRouter
from sqlalchemy.orm import Session
from sqlalchemy import text
import datetime
 
# Import SQLAlchemy SessionLocal factory for opening an isolated background DB session.
from app.db.session import SessionLocal
 
router = APIRouter(tags=["Scheduled Tasks"])
 
# Function: get_monthly_table_name
# Purpose: Format the dynamic monthly attendance table name for a given date.
# Inputs: date_obj (datetime.date).
# Outputs: Table name string formatted as attendance_YYYY_MM.
def get_monthly_table_name(date_obj: datetime.date):
    """Returns the dynamic monthly table name based on date."""
    return f"attendance_{date_obj.year}_{date_obj.month:02d}"
 
# Function: is_week_off
# Purpose: Determine whether a given date is Sunday (weekday 6) or the 4th Saturday of the month (day 22..28).
# Inputs: date_obj (datetime.date).
# Outputs: True if week off, otherwise False.
def is_week_off(date_obj: datetime.date) -> bool:
    """Returns True if the date is a Sunday or the 4th Saturday."""
    # In Python's datetime, Monday is 0 and Sunday is 6.
    day_of_week = date_obj.weekday()
   
    if day_of_week == 6:  # 6 = Sunday
        return True
       
    if day_of_week == 5:  # 5 = Saturday
        # The 4th occurrence of any weekday in a month always falls between the 22nd and 28th.
        if 22 <= date_obj.day <= 28:
            return True
           
    return False
 
# Import IST current-date helper to ensure midnight job evaluates Indian Standard Time dates.
from app.services.attendance_service import get_ist_today

# Function: run_daily_absent_check
# Purpose: Evaluate yesterday (IST) for every employee lacking an attendance row and insert Holiday, Week Off, approved leave category, or Absent.
# Inputs: None.
# Outputs: None (inserts missing attendance rows and commits transaction).
def run_daily_absent_check():
    """
    Called by background scheduler shortly after midnight.
    Accurately marks missing records in IST as 'On Leave', 'Holiday', 'Week Off', or 'Absent'.
    """
    db = SessionLocal()
    try:
        # Check IST yesterday to avoid UTC date boundary drift around midnight.
        yesterday = get_ist_today() - datetime.timedelta(days=1)
        table_name = get_monthly_table_name(yesterday)

        # 1. Check if yesterday was an official company holiday in organization_calendar.
        is_holiday = False
        try:
            h_row = db.execute(
                text("SELECT status, holiday_name FROM organization_calendar WHERE date = :d"),
                {"d": yesterday}
            ).mappings().first()
            if h_row and str(h_row.get("status") or "").upper() == "HOLIDAY":
                is_holiday = True
        except Exception:
            pass

        # Choose baseline fallback status when employee has neither punches nor approved leave.
        if is_holiday:
            default_status = "Holiday"
        elif is_week_off(yesterday):
            default_status = "Week Off"
        else:
            default_status = "Absent"

        # 2. Collect all approved leaves covering yesterday from monthly leave table and master leave_requests.
        approved_leaves = {}
        leave_table = f"leave_{yesterday.year}_{yesterday.month:02d}"
        try:
            l_rows = db.execute(
                text(f"""
                    SELECT emp_code, category, status, overall_status
                    FROM {leave_table}
                    WHERE start_date <= :d AND end_date >= :d
                      AND (UPPER(overall_status) = 'APPROVED' OR UPPER(status) = 'APPROVED')
                """),
                {"d": yesterday}
            ).mappings().all()
            for lr in l_rows:
                approved_leaves[lr["emp_code"]] = lr.get("category") or "On Leave"
        except Exception:
            pass

        try:
            l_rows2 = db.execute(
                text("""
                    SELECT emp_code, category, status, overall_status
                    FROM leave_requests
                    WHERE start_date <= :d AND end_date >= :d
                      AND (UPPER(overall_status) = 'APPROVED' OR UPPER(status) = 'APPROVED')
                """),
                {"d": yesterday}
            ).mappings().all()
            for lr in l_rows2:
                if lr["emp_code"] not in approved_leaves:
                    approved_leaves[lr["emp_code"]] = lr.get("category") or "On Leave"
        except Exception:
            pass

        # 3. Query all employees who do not have an attendance entry for yesterday yet.
        missing_emps = db.execute(
            text(f"""
                SELECT p.emp_code
                FROM profile_master p
                WHERE p.emp_code NOT IN (
                    SELECT emp_code FROM {table_name} WHERE date = :target_date
                )
            """),
            {"target_date": yesterday}
        ).fetchall()

        # 4. Insert a 0-hour status row preserving approved leaves before applying default_status.
        for row in missing_emps:
            emp_code = row[0]
            emp_status = approved_leaves.get(emp_code, default_status)
            try:
                db.execute(
                    text(f"""
                        INSERT INTO {table_name} (emp_code, date, status, hours_completed)
                        VALUES (:code, :date, :status, 0)
                    """),
                    {"code": emp_code, "date": yesterday, "status": emp_status}
                )
            except Exception:
                pass

        db.commit()
        print(f"✅ Daily attendance check completed for {yesterday}: processed {len(missing_emps)} employees.")
    except Exception as e:
        db.rollback()
        print(f"❌ Error during daily attendance check: {e}")
    finally:
        db.close()
 
# Function: manual_absent_check
# Purpose: Manual API trigger to run yesterday's absent/holiday/week-off backfill on demand.
# Inputs: None.
# Outputs: Confirmation JSON message.
@router.post("/trigger-absent-check")
def manual_absent_check():
    """Manual trigger to execute the daily check for testing purposes[cite: 131]."""
    run_daily_absent_check()
    return {"message": "Absent/Week Off check executed successfully"}