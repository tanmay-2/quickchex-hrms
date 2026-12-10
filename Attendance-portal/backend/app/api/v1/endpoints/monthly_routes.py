# ==============================================================================
# QUICKCHEX HRMS BACKEND - MONTHLY_ROUTES.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/monthly_routes.py
# Purpose: FastAPI route controller for fetching and creating employee monthly sheet records.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.models.monthly_sheet_model.MonthlySheet (monthly_sheets table)
# API Routes / Endpoints:
#   • router.get('/monthly-sheets/by-employee') -> get_monthly_sheet()
#   • router.post('/monthly-sheets/') -> create_monthly_sheet()
# Classes / Data Models:
#   • SheetCreate
# ==============================================================================

# FastAPI, SQLAlchemy, Pydantic, and project DB/model imports
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.db.session import get_db
from app.models.monthly_sheet_model import MonthlySheet

# Router for monthly sheet endpoints
router = APIRouter(tags=["Monthly Sheets"])

# Request payload schema for creating or looking up an employee's monthly sheet
# Purpose: Validate JSON body sent from the frontend.
# Fields: emp_code (str), month (int), year (int).
class SheetCreate(BaseModel):
    emp_code: str
    month: int
    year: int

# Route to retrieve a monthly sheet for a specific employee, month, and year
# Purpose: Look up an existing MonthlySheet record by employee code, month, and year.
# Inputs: emp_code (str), month (int), year (int), db (SQLAlchemy Session).
# Outputs: Matching MonthlySheet object, or {"id": None, "message": "No sheet found"} if absent.
@router.get("/monthly-sheets/by-employee")
def get_monthly_sheet(emp_code: str, month: int, year: int, db: Session = Depends(get_db)):
    # Query MonthlySheet matching the employee code and target month/year
    sheet = db.query(MonthlySheet).filter(
        MonthlySheet.emp_code == emp_code,
        MonthlySheet.month == month,
        MonthlySheet.year == year
    ).first()
    
    # Return a placeholder payload instead of 404 when no sheet exists yet
    if not sheet:
        return {"id": None, "message": "No sheet found"}
    return sheet

# Route to create a monthly sheet if one does not already exist
# Purpose: Idempotently create a MonthlySheet record for an employee/month/year.
# Inputs: sheet_data (SheetCreate payload), db (SQLAlchemy Session).
# Outputs: Existing MonthlySheet if already present, otherwise the newly created MonthlySheet.
@router.post("/monthly-sheets/")
def create_monthly_sheet(sheet_data: SheetCreate, db: Session = Depends(get_db)):
    # Check whether a sheet already exists for this employee, month, and year
    existing = db.query(MonthlySheet).filter(
        MonthlySheet.emp_code == sheet_data.emp_code,
        MonthlySheet.month == sheet_data.month,
        MonthlySheet.year == sheet_data.year
    ).first()
    
    # Return existing sheet to avoid duplicate rows
    if existing:
        return existing

    # Create and persist the new MonthlySheet record
    new_sheet = MonthlySheet(
        emp_code=sheet_data.emp_code, 
        month=sheet_data.month, 
        year=sheet_data.year
    )
    db.add(new_sheet)
    db.commit()
    db.refresh(new_sheet)
    return new_sheet
