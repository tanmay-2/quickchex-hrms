# ==============================================================================
# QUICKCHEX HRMS BACKEND - TASKS.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/tasks.py
# Purpose: FastAPI route controller for daily task logging, monthly sheet views,
#          and Excel export of employee task records.
# Connects to:
#   - app.db.session (get_db) for database sessions
#   - app.schemas.task (TaskCreate, TaskResponse) for request/response validation
#   - app.services.task_service (create_or_update_task, get_tasks_by_sheet,
#     get_monthly_tasks, export_monthly_tasks) for task business logic & DB queries
#   - app.core.dependencies (get_current_user) for JWT authentication and roles
# API Routes / Endpoints:
#   - POST / -> create_task()
#   - GET /by-sheet/{sheet_id} -> read_tasks_by_sheet()
#   - GET /monthly/{sheet_id} -> get_monthly()
#   - GET /export/{sheet_id} -> export_tasks()
# ==============================================================================

# FastAPI routing, dependency injection, HTTP errors, and streaming file responses
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from fastapi.responses import StreamingResponse
 
# Database session, Pydantic schemas, task service helpers, and auth dependency
from app.db.session import get_db
from app.schemas.task import TaskCreate, TaskResponse
from app.services.task_service import (
    create_or_update_task,
    get_tasks_by_sheet,
    get_monthly_tasks,
    export_monthly_tasks
)
from app.core.dependencies import get_current_user
 
# Router instance mounted by the v1 API router for task endpoints
router = APIRouter()
 
 
# ==========================================
# EMPLOYEE -> CREATE / UPDATE TASK
# ==========================================
# Purpose: Allows an authenticated employee to create a new task or update an existing one.
# Inputs: task (TaskCreate payload), db (DB session), user (authenticated user profile).
# Output: TaskResponse object representing the saved task.
@router.post("/", response_model=TaskResponse)
def create_task(
    task: TaskCreate,
    db: Session = Depends(get_db),
    # Pass the authenticated user so the service knows who owns the task
    user = Depends(get_current_user)
):
    # Delegate task creation or update to the service layer with user context
    return create_or_update_task(db, task, user)
 
 
# ==========================================
# TL / ADMIN -> VIEW TASKS BY SHEET
# ==========================================
# Purpose: Fetches all tasks belonging to a specific task sheet for Team Leads or Admins.
# Inputs: sheet_id (int), db (DB session), user (authenticated user profile).
# Output: List of TaskResponse objects for that sheet.
@router.get("/by-sheet/{sheet_id}", response_model=list[TaskResponse])
def read_tasks_by_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    user = Depends(get_current_user)
):
    # Restrict sheet-wide task viewing to Team Leads and Admins
    if user.role.lower() not in ["team lead", "admin"]:
        raise HTTPException(status_code=403, detail="Access denied")
 
    return get_tasks_by_sheet(db, sheet_id)
 
 
# ==========================================
# TL / ADMIN -> MONTHLY VIEW
# ==========================================
# Purpose: Returns aggregated monthly task data for a given sheet and month.
# Inputs: sheet_id (int), month (str, e.g. 'YYYY-MM'), db (DB session), user (authenticated user).
# Output: Monthly task summary data from task_service.
@router.get("/monthly/{sheet_id}")
def get_monthly(
    sheet_id: int,
    month: str,
    db: Session = Depends(get_db),
    user = Depends(get_current_user)
):
    # Restrict monthly task reports to Team Leads and Admins
    if user.role.lower() not in ["team lead", "admin"]:
        raise HTTPException(status_code=403, detail="Access denied")
 
    return get_monthly_tasks(db, user, sheet_id, month)
 
 
# ==========================================
# TL -> EXPORT EXCEL
# ==========================================
# Purpose: Exports a sheet's monthly task report as a downloadable Excel (.xlsx) file.
# Inputs: sheet_id (int), month (str), db (DB session), user (authenticated Team Lead).
# Output: StreamingResponse containing the generated monthly_tasks.xlsx spreadsheet.
@router.get("/export/{sheet_id}")
def export_tasks(
    sheet_id: int,
    month: str,
    db: Session = Depends(get_db),
    user = Depends(get_current_user)
):
    # Only Team Leads are permitted to download the Excel export
    if user.role.lower() != "team lead":
        raise HTTPException(status_code=403, detail="Only TL can download")
 
    # Fetch monthly task data and convert it into an in-memory Excel stream
    data = get_monthly_tasks(db, user, sheet_id, month)
    file_stream = export_monthly_tasks(data)
 
    # Stream the Excel workbook back to the browser as a file attachment
    return StreamingResponse(
        file_stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename=monthly_tasks.xlsx"
        }
    )
 