# ==============================================================================
# QUICKCHEX HRMS BACKEND - HIERARCHY.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/hierarchy.py
# Purpose: FastAPI route controller for querying organizational reporting hierarchy.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.models.user.User (users table with manager_id relationship)
#   - app.core.dependencies.get_current_user (authenticated user dependency)
# API Routes / Endpoints:
#   • router.get('/my-team') -> my_team()
# ==============================================================================

# FastAPI routing/dependency tools, SQLAlchemy session, DB/auth helpers, and User model
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.user import User
from app.core.dependencies import get_current_user

# Router for hierarchy endpoints
router = APIRouter()

# Route to fetch the authenticated manager's direct reportees
# Purpose: Retrieve all users whose manager_id matches the current user's ID.
# Inputs: db (SQLAlchemy Session), user (authenticated User from get_current_user).
# Outputs: List of User ORM objects belonging to the current user's team.
@router.get("/my-team")
def my_team(db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):

    # Query direct reportees linked to the logged-in user's ID
    team = db.query(User).filter(User.manager_id == user.id).all()

    return team
