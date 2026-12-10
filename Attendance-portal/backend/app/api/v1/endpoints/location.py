# ==============================================================================
# QUICKCHEX HRMS BACKEND - LOCATION.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/location.py
# Purpose: FastAPI route controller for fetching user GPS/location records.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.schemas.location.LocationWithUserResponse (response schema)
#   - app.services.location_service (get_all_user_locations, get_last_location)
#   - app.core.dependencies (require_roles, get_current_user)
#   - app.core.constants.ADMIN and app.models.user.User
# API Routes / Endpoints:
#   • router.get('/', response_model=List[LocationWithUserResponse]) -> get_all_locations_api()
#   • router.get('/me') -> get_my_last_location()
# ==============================================================================

# FastAPI, SQLAlchemy, and typing imports
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List

# Project database, schema, service, auth dependency, constant, and model imports
from app.db.session import get_db
from app.schemas.location import LocationWithUserResponse
from app.services.location_service import get_all_user_locations, get_last_location
from app.core.dependencies import require_roles, get_current_user
from app.core.constants import ADMIN
from app.models.user import User

# Router mounted under /locations
router = APIRouter(prefix="/locations", tags=["Location"])


# Admin-only route to retrieve location records for all users
# Purpose: Fetch all tracked user locations for administrative review.
# Inputs: db (SQLAlchemy Session), _ (enforces ADMIN role via require_roles).
# Outputs: List of LocationWithUserResponse items.
@router.get("/", response_model=List[LocationWithUserResponse])
def get_all_locations_api(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles([ADMIN]))
):
    # Delegate fetching all user locations to the location service
    return get_all_user_locations(db)


# Authenticated user route to fetch the caller's most recent location
# Purpose: Return the last recorded location for the currently logged-in user.
# Inputs: db (SQLAlchemy Session), user (authenticated User).
# Outputs: Latest location record for the user (from get_last_location).
@router.get("/me")
def get_my_last_location(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    # Delegate lookup of the current user's latest location to the location service
    return get_last_location(db, user.id)
