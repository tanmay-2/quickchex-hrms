# ==============================================================================
# QUICKCHEX HRMS BACKEND - REGULARIZATION.PY
# Path: Attendance-portal/backend/app/schemas/regularization.py
# Purpose: Pydantic schemas for attendance regularization requests, approvals, and responses.
# Connected modules: app.models.regularization; app.api.v1.endpoints.regularization (currently uses raw payloads).
# ==============================================================================

# Import Pydantic base model, date/datetime types, and typing helpers
from pydantic import BaseModel
from datetime import date, datetime
from typing import Optional, Any

# Purpose: Validates an employee's attendance regularization request payload.
# Inputs: target_date, issued_for_in_time, issued_for_out_time, comment (all optional).
# Outputs: Validated RegularizationCreate schema instance.
class RegularizationCreate(BaseModel):
    # Target attendance date and requested corrected punch times
    target_date: Optional[Any] = None
    issued_for_in_time: Optional[Any] = None
    issued_for_out_time: Optional[Any] = None
    # Employee explanation for the regularization request
    comment: Optional[str] = None
 
# Purpose: Validates a manager or admin status update on a regularization request.
# Inputs: status ("Approved" or "Rejected").
# Outputs: Validated RegularizationStatusUpdate schema instance.
class RegularizationStatusUpdate(BaseModel):
    # New approval status value ("Approved" or "Rejected")
    status: str
 
# Purpose: Formats a regularization record for API responses.
# Inputs: id, emp_code, request_date, target_date, in/out times, comment, status.
# Outputs: Serialized RegularizationResponse schema instance.
class RegularizationResponse(BaseModel):
    # Record identifier and employee code
    id: int
    emp_code: str
    # Submission date, target attendance date, and requested punch times
    request_date: Optional[Any] = None
    target_date: Optional[Any] = None
    issued_for_in_time: Optional[Any] = None
    issued_for_out_time: Optional[Any] = None
    # Request comment and current approval status
    comment: Optional[str] = None
    status: str
 
    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True
 
 