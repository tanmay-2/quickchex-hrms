# ==============================================================================
# QUICKCHEX HRMS BACKEND - LEAVE.PY
# Path: Attendance-portal/backend/app/schemas/leave.py
# Purpose: Pydantic schemas for validating leave applications and formatting leave responses.
# Connected modules: app.models.leave (LeaveRequest model); leave endpoints handle payloads directly.
# ==============================================================================

# Import Pydantic base model, date type, and optional type helper
from pydantic import BaseModel
from datetime import date
from typing import Optional
 
# Purpose: Validates an employee leave request payload (supports half-day leaves).
# Inputs: emp_code, category, start_date, end_date, total_days, reason, has_half_days, half_day_details.
# Outputs: Validated LeaveCreate schema instance.
class LeaveCreate(BaseModel):
    # Employee and leave type identifiers
    emp_code: str  
    category: str
    # Requested leave date range and duration (float allows 0.5-day increments)
    start_date: date
    end_date: date
    total_days: float  # Must be float to accept 0.5-day leaves
    # Leave reason and optional half-day metadata from frontend
    reason: str
    has_half_days: bool = False
    half_day_details: Optional[str] = None  # Comma-separated half-day dates
 
# Purpose: Formats a leave request record for API responses.
# Inputs: Leave ORM fields (id, emp_code, category, dates, total_days, status, reason, half-day info).
# Outputs: Serialized LeaveResponse schema instance.
class LeaveResponse(BaseModel):
    # Leave record identifier and employee code
    id: int
    emp_code: str
    # Leave category, date range, and total days as float
    category: str
    start_date: date
    end_date: date
    total_days: float
    # Approval status, reason, and half-day flags/details
    status: str
    reason: str
    has_half_days: bool
    half_day_details: Optional[str]
 
    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True  # Pydantic v2 equivalent of orm_mode
 