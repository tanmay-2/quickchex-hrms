# ==============================================================================
# QUICKCHEX HRMS BACKEND - LEAVE.PY
# Path: Attendance-portal/backend/app/models/leave.py
# Purpose: Defines SQLAlchemy ORM models for employee leave requests, leave
#          balances, and company holidays.
# Connected Modules / Tables:
#   - Tables: leave_requests (FK to profile_master.emp_code), leave_balances, holidays
#   - Related Models: Profile (app.models.profile_model via `leaves` relationship)
#   - API / Services: app.api.v1.endpoints.{admin_api, attendance_api, chatbot_api, manager_api},
#                     app.services.{leave_service, aicogni_service, teams_notifier, profile_service},
#                     app.db.{init_db, seed}, app.main, app.models.__init__
# ==============================================================================

# SQLAlchemy column types, ORM relationship helper, and declarative Base
from sqlalchemy import Column, String, Date, Float, ForeignKey, Integer, Boolean, DateTime
from sqlalchemy.orm import relationship
from app.db.base import Base

# Purpose: ORM model mapping employee leave applications and two-level approval state in `leave_requests`.
# Inputs/Columns: Employee code, leave category/dates/duration, reason, manager and admin review fields.
# Outputs: SQLAlchemy LeaveRequest instances linked to the employee's Profile record.
class LeaveRequest(Base):
    # Target database table name
    __tablename__ = "leave_requests"

    # Primary key and foreign-key link to the employee's profile
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String, ForeignKey("profile_master.emp_code"))
   
    # Leave type and requested date range
    category = Column(String)
    start_date = Column(Date)
    end_date = Column(Date)
   
    # Total leave days and half-day breakdown metadata
    total_days = Column(Float)
    has_half_days = Column(Boolean, default=False)
    half_day_details = Column(String, nullable=True)
   
    # Employee reason and overall status string
    reason = Column(String)
    status = Column(String, default="Pending")

    # Two-level approval workflow fields (manager and admin review tracking)
    overall_status = Column(String, default="PENDING_MANAGER")
    manager_status = Column(String, default="PENDING")
    admin_status = Column(String, default="PENDING")
    manager_reviewed_by = Column(String, nullable=True)
    manager_reviewed_at = Column(DateTime, nullable=True)
    manager_comment = Column(String, nullable=True)
    manager_rejection_reason = Column(String, nullable=True)
    admin_reviewed_by = Column(String, nullable=True)
    admin_reviewed_at = Column(DateTime, nullable=True)
    admin_comment = Column(String, nullable=True)
    admin_rejection_reason = Column(String, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    employee_name = Column(String, nullable=True)
    manager_id = Column(String, nullable=True)
    manager_name = Column(String, nullable=True)
    approval_level = Column(Integer, default=1)

    # ORM relationship back to the employee's Profile record
    employee = relationship("Profile", back_populates="leaves")


# Purpose: ORM model tracking allowed and used leave quotas per employee in `leave_balances`.
# Inputs/Columns: Unique employee code, allowed leave days, and used leave days.
# Outputs: SQLAlchemy LeaveBalance instances.
class LeaveBalance(Base):
    # Target database table name
    __tablename__ = "leave_balances"
    # Primary key, unique employee code, and leave balance counters
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String, unique=True, index=True)
    allowed_leaves = Column(Float, default=21.0)
    used_leaves = Column(Float, default=0.0)


# Purpose: ORM model storing company holiday dates and metadata in `holidays`.
# Inputs/Columns: Holiday name, date, weekday label, holiday type, active status, creation timestamp.
# Outputs: SQLAlchemy Holiday instances.
class Holiday(Base):
    # Target database table name
    __tablename__ = "holidays"
    # Primary key and holiday calendar details
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    holiday_date = Column(Date, nullable=False)
    day_of_week = Column(String(50), nullable=True)
    # Classification (e.g. Gazetted), active flag, and creation timestamp
    type = Column(String(50), default="Gazetted")
    status = Column(String(50), default="Active")
    created_at = Column(DateTime, default=DateTime)