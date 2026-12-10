# SQLAlchemy ORM model and Pydantic request schemas for compensatory-off (comp-off) tracking.
# Connected to: `app.db.base.Base`, the `comp_offs` database table, and comp-off API routes.

# SQLAlchemy column types, date/time utilities, Pydantic BaseModel, and declarative Base
from sqlalchemy import Column, Integer, String, Date, Text, DateTime
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel
from app.db.base import Base

# Purpose: ORM model mapping compensatory-off requests and approval state to the `comp_offs` table.
# Inputs: Inherits SQLAlchemy declarative `Base`.
# Outputs: Database-mapped `CompOff` entity.
class CompOff(Base):
    __tablename__ = "comp_offs"

    # Primary key and employee identification fields
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), index=True, nullable=False)
    employee_name = Column(String(100), nullable=True)
    department = Column(String(100), nullable=True, default="Operations")

    # Comp-off application dates, half-day/duration details, redemption date, and reason
    applied_on = Column(Date, nullable=False, default=date.today)
    applied_for = Column(Date, nullable=False)
    is_half_day = Column(String(10), nullable=False, default="No")
    duration = Column(String(50), nullable=False, default="1 Day (8 Hours)")
    used_on = Column(String(50), nullable=False, default="—")
    comment = Column(Text, nullable=True)

    # Approval workflow state and reviewer audit fields
    status = Column(String(50), nullable=False, default="Pending")  # Pending, Approved, Rejected
    level = Column(String(50), nullable=False, default="Level 1")  # Level 1, Completed
    reviewed_by = Column(String(100), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

# Purpose: Pydantic request schema for submitting a comp-off entry (accepts snake_case and camelCase keys).
# Inputs: Optional employee, date, duration, comment, and status strings from API payloads.
# Outputs: Validated `CompOffCreate` payload object.
class CompOffCreate(BaseModel):
    # Employee identifiers in snake_case and camelCase variants
    emp_code: Optional[str] = None
    empCode: Optional[str] = None
    employee_name: Optional[str] = None
    employeeName: Optional[str] = None
    employee: Optional[str] = None
    department: Optional[str] = None

    # Comp-off date and duration fields in snake_case and camelCase variants
    applied_on: Optional[str] = None
    appliedOn: Optional[str] = None
    applied_for: Optional[str] = None
    appliedFor: Optional[str] = None
    is_half_day: Optional[str] = None
    isHalfDay: Optional[str] = None
    duration: Optional[str] = None
    comment: Optional[str] = None
    status: Optional[str] = None

# Purpose: Pydantic request schema for approving or rejecting a comp-off request.
# Inputs: Optional decision `status`, review `comment`, and `reviewed_by` identifier.
# Outputs: Validated `CompOffReview` payload object.
class CompOffReview(BaseModel):
    status: Optional[str] = None
    comment: Optional[str] = None
    reviewed_by: Optional[str] = None
