# ==============================================================================
# QUICKCHEX HRMS BACKEND - DAILY_TASK_SCHEMA.PY
# Path: Attendance-portal/backend/app/schemas/daily_task_schema.py
# Purpose: Pydantic request and response schemas for monthly task sheets and daily task entries.
# Connects to: pydantic (BaseModel), app/models/monthly_sheet_model.py (MonthlySheet), and app/models/task_model.py (DailyTask).
# Classes / Data Models:
#   • MonthlySheetCreate
#   • MonthlySheetResponse
#   • DailyTaskCreate
#   • DailyTaskResponse
# ==============================================================================

# Import Pydantic BaseModel, date type, and Optional typing helper.
from pydantic import BaseModel
from datetime import date
from typing import Optional

# --- Monthly sheet request and response schemas ---

# Class: MonthlySheetCreate
# Purpose: Validate the input payload when creating a monthly task sheet for an employee.
# Inputs: emp_code (str), month (int), year (int).
# Outputs: Validated MonthlySheetCreate instance.
class MonthlySheetCreate(BaseModel):
    emp_code: str  # Employee code stored strictly as a string
    month: int
    year: int

# Class: MonthlySheetResponse
# Purpose: Serialize a MonthlySheet database record for API responses.
# Inputs: MonthlySheet ORM model or matching dictionary.
# Outputs: Validated MonthlySheetResponse instance.
class MonthlySheetResponse(BaseModel):
    # Sheet identifier, owner employee code, period, working day count, and status.
    id: int
    emp_code: str
    month: int
    year: int
    total_working_days: int
    status: str

    # Class: Config
    # Purpose: Enable ORM attribute reading for MonthlySheetResponse.
    # Inputs: None.
    # Outputs: Pydantic configuration with from_attributes enabled.
    class Config:
        # Allow Pydantic to read fields directly from SQLAlchemy model attributes.
        from_attributes = True

# --- Daily task request and response schemas ---

# Class: DailyTaskCreate
# Purpose: Validate the input payload when adding a daily task entry to a monthly sheet.
# Inputs: monthly_sheet_id (int), task_date (date), task_title (str), description (Optional[str]), status (str).
# Outputs: Validated DailyTaskCreate instance.
class DailyTaskCreate(BaseModel):
    # Parent sheet link, task date, title, optional description, and default completion status.
    monthly_sheet_id: int
    task_date: date
    task_title: str
    description: Optional[str] = None
    status: str = "COMPLETED"

# Class: DailyTaskResponse
# Purpose: Serialize a DailyTask database record for API responses.
# Inputs: DailyTask ORM model or matching dictionary.
# Outputs: Validated DailyTaskResponse instance.
class DailyTaskResponse(BaseModel):
    # Task fields including parent sheet reference, date, title, description, status, and optional designation.
    id: int
    monthly_sheet_id: int
    task_date: date
    task_title: str
    description: Optional[str]
    status: str
    designation: Optional[str] = None

    # Class: Config
    # Purpose: Enable ORM attribute reading for DailyTaskResponse.
    # Inputs: None.
    # Outputs: Pydantic configuration with from_attributes enabled.
    class Config:
        # Allow Pydantic to read fields directly from SQLAlchemy model attributes.
        from_attributes = True