# ==============================================================================
# QUICKCHEX HRMS BACKEND - ATTENDANCE_SCHEMA.PY
# Path: Attendance-portal/backend/app/schemas/attendance_schema.py
# Purpose: Pydantic response schema for serializing employee attendance records.
# Connects to: pydantic (BaseModel) and attendance ORM/record models (app/models/attendance.py). Currently standalone/not directly imported by endpoints.
# Classes / Data Models:
#   • AttendanceResponse
# ==============================================================================

# Import Pydantic BaseModel, Optional helper, and date/datetime types.
from pydantic import BaseModel
from typing import Optional
from datetime import date, datetime
 
# Class: AttendanceResponse
# Purpose: Serialize an attendance record with punch timestamps, locations, hours, remarks, and punch image paths.
# Inputs: Attendance ORM model or dictionary matching the declared fields.
# Outputs: Validated AttendanceResponse model for API serialization.
class AttendanceResponse(BaseModel):
    # Core attendance record identifier, employee code, and punch timestamps.
    id: int
    emp_code: str
    date: Optional[datetime] = None
    punch_in_time: Optional[datetime] = None
    punch_out_time: Optional[datetime] = None
    # Punch locations and attendance status.
    punch_in_location: Optional[str] = None
    punch_out_location: Optional[str] = None
    status: Optional[str] = None
    
    # Optional attendance remark and total worked hours.
    remark: Optional[str] = None 
    hours_completed: Optional[float] = None
   
    # Optional punch-in and punch-out selfie/capture image paths.
    punch_in_image: Optional[str] = None
    punch_out_image: Optional[str] = None
 
    # Class: Config
    # Purpose: Enable reading field values directly from ORM model attributes.
    # Inputs: None.
    # Outputs: Pydantic configuration with from_attributes enabled.
    class Config:
        from_attributes = True  # Allow serialization directly from SQLAlchemy ORM objects