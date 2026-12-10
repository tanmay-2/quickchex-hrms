# ==============================================================================
# QUICKCHEX HRMS BACKEND - EMPLOYEE_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/employee_api.py
# Purpose: FastAPI route controller for listing employee profiles.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.models.profile_model.Profile (employee profiles table)
# API Routes / Endpoints:
#   • router.get('/') -> get_employees()
# ==============================================================================

# FastAPI routing/dependency tools, SQLAlchemy session, DB helper, and Profile model
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.profile_model import Profile

# Router mounted under /employees for employee-listing endpoints
router = APIRouter(prefix="/employees", tags=["Employees"])

# Route to fetch all employee profile records
# Purpose: Return every employee profile stored in the database.
# Inputs: db (SQLAlchemy Session injected via get_db).
# Outputs: List of Profile ORM objects.
@router.get("/")
def get_employees(db: Session = Depends(get_db)):
    # Query all rows from the Profile table
    employees = db.query(Profile).all()
    return employees
