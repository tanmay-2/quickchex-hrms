# ==============================================================================
# QUICKCHEX HRMS BACKEND - LOCATION.PY
# Path: Attendance-portal/backend/app/schemas/location.py
# Purpose: Pydantic response schemas for employee GPS/location log records.
# Connected modules: app.api.v1.endpoints.location (uses LocationWithUserResponse), app.models.location.
# ==============================================================================

# Import Pydantic base model and datetime type
from pydantic import BaseModel
from datetime import datetime


# Purpose: Formats a basic employee location record without user profile details.
# Inputs: id, user_id, latitude, longitude, type, created_at.
# Outputs: Serialized LocationResponse schema instance.
class LocationResponse(BaseModel):
    # Location record and user identifiers
    id: int
    user_id: int
    # GPS coordinates, punch/location type, and timestamp
    latitude: float
    longitude: float
    type: str
    created_at: datetime

    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True


# Purpose: Formats a location record joined with user name and email for admin listing endpoints.
# Inputs: id, user_id, user_name, email, latitude, longitude, type, created_at.
# Outputs: Serialized LocationWithUserResponse schema instance.
class LocationWithUserResponse(BaseModel):
    # Location record and user profile identifiers
    id: int
    user_id: int
    user_name: str
    email: str
    # GPS coordinates, punch/location type, and timestamp
    latitude: float
    longitude: float
    type: str
    created_at: datetime

    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True