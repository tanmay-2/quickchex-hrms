# ==============================================================================
# QUICKCHEX HRMS BACKEND - WORK_LOCATION.PY
# Path: Attendance-portal/backend/app/models/work_location.py
# Purpose: Defines SQLAlchemy ORM models for client sites, global attendance/geofence
#          settings, and per-employee work-mode assignments.
# Connected Modules / Tables:
#   - app.db.base.Base (ORM base class)
#   - client_sites (database table mapped by ClientSite)
#   - attendance_settings (database table mapped by AttendanceSettings)
#   - employee_work_mode_assignments (database table mapped by EmployeeWorkModeAssignment)
# ==============================================================================

# Import SQLAlchemy column types, datetime for timestamps, and the shared ORM Base
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text
from datetime import datetime
from app.db.base import Base

# SQLAlchemy ORM model for external client work sites and their GPS geofence bounds.
# Inputs/Outputs: Maps rows in 'client_sites' to Python object attributes.
class ClientSite(Base):
    # Target database table name
    __tablename__ = "client_sites"

    # Site identification and address columns
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    client_name = Column(String(150), nullable=True)
    address = Column(Text, nullable=True)

    # GPS coordinates and allowed geofence radius in meters
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    allowed_radius = Column(Float, default=200.0)  # meters

    # Active status flag and audit timestamps
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# SQLAlchemy ORM model storing global office geofence and WFH attendance rules.
# Inputs/Outputs: Maps rows in 'attendance_settings' to Python object attributes.
class AttendanceSettings(Base):
    # Target database table name
    __tablename__ = "attendance_settings"

    # Primary key and head-office location/geofence configuration
    id = Column(Integer, primary_key=True, index=True)
    office_name = Column(String(150), default="LA ESFERA Head Office")
    office_address = Column(Text, default="Mumbai, Maharashtra, India")
    office_latitude = Column(Float, default=19.1324)
    office_longitude = Column(Float, default=72.9278)
    office_radius = Column(Float, default=100.0)
    enforce_geofence = Column(Boolean, default=False)

    # Global work-from-home (WFH) eligibility and verification flags
    wfh_enabled = Column(Boolean, default=True)
    wfh_requires_approval = Column(Boolean, default=False)
    wfh_requires_location = Column(Boolean, default=True)
    wfh_requires_camera = Column(Boolean, default=True)

    # JSON-encoded list of enabled work modes and last update timestamp
    allowed_work_modes = Column(Text, default='["OFFICE","WFH","CLIENT_SITE"]')
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# SQLAlchemy ORM model storing per-employee work-mode permissions and client site assignments.
# Inputs/Outputs: Maps rows in 'employee_work_mode_assignments' to Python object attributes.
class EmployeeWorkModeAssignment(Base):
    # Target database table name
    __tablename__ = "employee_work_mode_assignments"

    # Primary key and unique employee code
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), unique=True, index=True, nullable=False)

    # Per-employee allowed work mode flags
    allow_office = Column(Boolean, default=True)
    allow_wfh = Column(Boolean, default=True)
    allow_client_site = Column(Boolean, default=True)

    # JSON-encoded list of assigned client site IDs and update timestamp
    assigned_client_site_ids = Column(Text, default="[]")  # JSON encoded list of client site IDs
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
