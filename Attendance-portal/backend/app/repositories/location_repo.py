# ==============================================================================
# QUICKCHEX HRMS BACKEND - LOCATION_REPO.PY
# Path: Attendance-portal/backend/app/repositories/location_repo.py
# Purpose: Data access repository for saving and querying user GPS check-in/check-out
#          location entries.
# Connected Modules / Tables:
#   - app.models.location.Location (ORM model for 'locations' table; currently commented out)
# ==============================================================================

# Import SQLAlchemy session and the Location ORM model
from sqlalchemy.orm import Session
from app.models.location import Location


# Create and persist a new GPS location record for a user.
# Inputs: db (SQLAlchemy Session), user_id (int), lat (float), lon (float), loc_type (str, e.g. check-in/out).
# Outputs: Newly created and refreshed Location model instance.
def create_location(db: Session, user_id: int, lat: float, lon: float, loc_type: str):
    # Build the Location record with coordinates and event type
    location = Location(
        user_id=user_id,
        latitude=lat,
        longitude=lon,
        type=loc_type
    )
    # Persist and refresh the record to populate database-generated fields
    db.add(location)
    db.commit()
    db.refresh(location)
    return location


# Fetch all stored location records from the database.
# Inputs: db (SQLAlchemy Session).
# Outputs: List of all Location model instances.
def get_all_locations(db: Session):
    # Return every row in the locations table
    return db.query(Location).all()


# Fetch the most recent location record for a given user.
# Inputs: db (SQLAlchemy Session), user_id (int).
# Outputs: Most recent Location model instance for the user, or None if not found.
def get_last_location_by_user(db: Session, user_id: int):
    # Query locations for the user ordered newest-first and take the first match
    return (
        db.query(Location)
        .filter(Location.user_id == user_id)
        .order_by(Location.created_at.desc())
        .first()
    )