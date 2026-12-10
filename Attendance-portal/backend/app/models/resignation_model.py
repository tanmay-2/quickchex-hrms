# ==============================================================================
# File: Attendance-portal/backend/app/models/resignation_model.py
# Purpose: Defines the SQLAlchemy ORM model and Pydantic request/response schemas
#          for tracking active employee resignations and notice-period progress.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: resignations
# ==============================================================================

# Import SQLAlchemy column types, datetime helpers, typing, Pydantic BaseModel, and ORM Base
from sqlalchemy import Column, Integer, String, Date, Text, DateTime
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel
from app.db.base import Base

# Purpose: Store confirmed employee resignation records and notice-period dates.
# Inputs: Employee identity/organization snapshot, notice dates, reason, and status.
# Outputs: Resignation ORM instance mapped to the 'resignations' table.
class Resignation(Base):
    # Target database table name
    __tablename__ = "resignations"

    # Primary key and employee identity/organizational snapshot
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), index=True, nullable=False)
    name = Column(String(100), nullable=True)
    email = Column(String(100), nullable=True)
    department = Column(String(100), nullable=True)
    designation = Column(String(100), nullable=True)
    reporting_manager = Column(String(100), nullable=True)

    # Notice-period dates, exit reason, comments, status, and creation timestamp
    resignation_date = Column(Date, nullable=False, default=date.today)
    notice_period = Column(String(50), nullable=True, default="30 Days")
    last_working_day = Column(Date, nullable=False)
    primary_reason = Column(String(200), nullable=True)
    comment = Column(Text, nullable=True)
    status = Column(String(50), nullable=False, default="Active Notice")  # Active Notice, Urgent, Upcoming, Completed
    created_at = Column(DateTime, default=datetime.utcnow)

# Purpose: Validate incoming resignation creation payloads with snake_case or camelCase keys.
# Inputs: Optional employee identifiers, organizational fields, notice dates, and reasons.
# Outputs: Validated ResignationCreate Pydantic model.
class ResignationCreate(BaseModel):
    # Employee identifier and organizational fields (supports snake_case and camelCase inputs)
    emp_code: Optional[str] = None
    employeeId: Optional[str] = None
    employeeName: Optional[str] = None
    name: Optional[str] = None
    department: Optional[str] = None
    designation: Optional[str] = None
    reporting_manager: Optional[str] = None
    reportingManager: Optional[str] = None

    # Resignation dates, notice period, reason, and notes (supports snake_case and camelCase inputs)
    resignation_date: Optional[str] = None
    resignationDate: Optional[str] = None
    notice_period: Optional[str] = None
    noticePeriod: Optional[str] = None
    last_working_day: Optional[str] = None
    lastWorkingDay: Optional[str] = None
    proposed_last_working_day: Optional[str] = None
    primary_reason: Optional[str] = None
    reason: Optional[str] = None
    comment: Optional[str] = None
    notes: Optional[str] = None

# Purpose: Serialize resignation details along with computed notice-period progress metrics.
# Inputs: Resignation ORM attributes and optional computed day/progress fields.
# Outputs: ResignationResponse Pydantic model for JSON API responses.
class ResignationResponse(BaseModel):
    # Employee and organizational details
    id: int
    emp_code: str
    name: Optional[str] = None
    email: Optional[str] = None
    department: Optional[str] = None
    designation: Optional[str] = None
    reporting_manager: Optional[str] = None

    # Notice dates, reason, status, and computed notice-period progress metrics
    resignation_date: Optional[date] = None
    notice_period: Optional[str] = None
    last_working_day: Optional[date] = None
    primary_reason: Optional[str] = None
    comment: Optional[str] = None
    status: str = "Active Notice"
    total_notice_days: Optional[int] = None
    days_remaining: Optional[int] = None
    days_elapsed: Optional[int] = None
    progress_pct: Optional[int] = None

    # Purpose: Configure Pydantic to read values directly from ORM model attributes.
    # Inputs: None (class-level configuration).
    # Outputs: Enables attribute-based model conversion.
    class Config:
        # Allow loading directly from SQLAlchemy model instances
        from_attributes = True
