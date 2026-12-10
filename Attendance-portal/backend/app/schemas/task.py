# ==============================================================================
# QUICKCHEX HRMS BACKEND - TASK.PY
# Path: Attendance-portal/backend/app/schemas/task.py
# Purpose: Pydantic schemas for creating, returning, and updating daily employee tasks.
# Connected modules: app.api.v1.endpoints.tasks (TaskCreate, TaskResponse), app.models.task.
# ==============================================================================

# Import Pydantic base model, optional type helper, and date type
from pydantic import BaseModel
from typing import Optional
from datetime import date
 
 
# Purpose: Validates a new daily task submission linked to an employee's monthly task sheet.
# Inputs: monthly_sheet_id, task_date, task_title, description (optional).
# Outputs: Validated TaskCreate schema instance.
class TaskCreate(BaseModel):
    # Parent monthly sheet ID and date of the task
    monthly_sheet_id: int
    task_date: date
    # Short task title and optional detailed description
    task_title: str
    description: Optional[str] = None
 
 
# Purpose: Formats a daily task record for team lead, admin, and employee API responses.
# Inputs: id, task_date, task_title, description.
# Outputs: Serialized TaskResponse schema instance.
class TaskResponse(BaseModel):
    # Task identifier, date, title, and optional description
    id: int
    task_date: date
    task_title: str
    description: Optional[str]
 
    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True
 
 
# Purpose: Validates partial updates to an existing task (used for same-day edits).
# Inputs: task_title (optional), description (optional).
# Outputs: Validated TaskUpdate schema instance.
class TaskUpdate(BaseModel):
    # Editable task title and description fields
    task_title: Optional[str] = None
    description: Optional[str] = None
 