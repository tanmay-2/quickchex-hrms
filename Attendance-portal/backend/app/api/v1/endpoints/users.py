# ==============================================================================
# QUICKCHEX HRMS BACKEND - USERS.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/users.py
# Purpose: FastAPI route controller for user creation, current user lookup, and admin user listing.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.schemas.user (UserResponse, UserCreate)
#   - app.services.user_service (create_user_service, get_me_service, get_users_service)
#   - app.core.dependencies (get_current_user, require_roles)
#   - app.models.user.User and app.core.constants.ADMIN
# API Routes / Endpoints:
#   • router.post('/', response_model=UserResponse) -> create_user()
#   • router.get('/me', response_model=UserResponse) -> get_me()
#   • router.get('/', response_model=List[UserResponse]) -> get_users()
# ==============================================================================

# FastAPI, SQLAlchemy, and typing imports
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List

# Project database, schema, service, dependency, model, and role constant imports
from app.db.session import get_db
from app.schemas.user import UserResponse, UserCreate
from app.services.user_service import (
    create_user_service,
    get_me_service,
    get_users_service,
)
from app.core.dependencies import get_current_user, require_roles
from app.models.user import User
from app.core.constants import ADMIN

# Router for user endpoints
router = APIRouter()


# Route to create a new user account
# Purpose: Register/create a user via the user service.
# Inputs: data (UserCreate payload), db (SQLAlchemy Session).
# Outputs: Newly created UserResponse object.
@router.post("/", response_model=UserResponse)
def create_user(
    data: UserCreate,
    db: Session = Depends(get_db),
):
    # Delegate user creation to the user service
    return create_user_service(db, data)


# Route to fetch the currently authenticated user's details
# Purpose: Return profile/user info for the logged-in user.
# Inputs: db (SQLAlchemy Session), current_user (User from get_current_user).
# Outputs: UserResponse object for current_user.
@router.get("/me", response_model=UserResponse)
def get_me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Fetch the current user via the user service
    return get_me_service(db, current_user.id)


# Admin-only route to list all users
# Purpose: Return all user records for admin management.
# Inputs: db (SQLAlchemy Session), _ (enforces ADMIN role via require_roles).
# Outputs: List of UserResponse objects.
@router.get("/", response_model=List[UserResponse])
def get_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ADMIN])),
):
    # Delegate listing all users to the user service
    return get_users_service(db)
