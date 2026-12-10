# ==============================================================================
# QUICKCHEX HRMS BACKEND - LOCATION.PY
# Path: Attendance-portal/backend/app/models/location.py
# Purpose: Disabled (commented-out) placeholder for the `locations` SQLAlchemy
#          ORM model intended to store user GPS check-in/check-out coordinates.
# Connected Modules / Tables:
#   - Intended Table: locations (FK to users.id)
#   - References: app.repositories.location_repo (imports Location), and
#                 commented-out imports in app.db.base_class, app.db.init_db,
#                 and app.services.location_service
# ==============================================================================

# NOTE: The entire model definition below is currently commented out and inactive.
# It sketches a `Location` class with user_id, latitude, longitude, type, and created_at.
# from sqlalchemy import Column, Integer, Float, DateTime, ForeignKey, String
# from datetime import datetime
# from app.db.base import Base

# class Location(Base):
#     __tablename__ = "locations"

#     id = Column(Integer, primary_key=True, index=True)
#     user_id = Column(Integer, ForeignKey("users.id"))

#     latitude = Column(Float, nullable=False)
#     longitude = Column(Float, nullable=False)

#     type = Column(String, nullable=False)  # "check-in" / "check-out"

#     created_at = Column(DateTime, default=datetime.utcnow)