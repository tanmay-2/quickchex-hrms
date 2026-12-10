# Abstract SQLAlchemy ORM base model describing the columns of monthly `attendance_YYYY_MM` tables.
# Connected to: `app.db.base.Base`, `app.db.table_manager`, and monthly attendance queries.

# SQLAlchemy column types and declarative Base class
from sqlalchemy import Column, Integer, String, Date, DateTime, Float
from app.db.base import Base
 
# Purpose: Abstract ORM blueprint defining shared columns for dynamically created monthly attendance tables.
# Inputs: Inherits SQLAlchemy declarative `Base`.
# Outputs: Column mapping shared across `attendance_YYYY_MM` tables (no static `attendance` table).
class Attendance(Base):
    # Mark abstract so SQLAlchemy does not expect a single static `attendance` table
    __abstract__ = True
 
    # Primary key, employee identifier, and attendance date
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String, index=True)
    date = Column(Date)

    # Punch-in and punch-out timestamps, location strings, and selfie image references
    punch_in_time = Column(DateTime, nullable=True)
    punch_out_time = Column(DateTime, nullable=True)
    punch_in_location = Column(String, nullable=True)
    punch_out_location = Column(String, nullable=True)
    punch_in_image = Column(String, nullable=True)
    punch_out_image = Column(String, nullable=True)

    # GPS coordinates and accuracy (in meters) captured during punch-in and punch-out
    punch_in_latitude = Column(Float, nullable=True)
    punch_in_longitude = Column(Float, nullable=True)
    punch_in_accuracy = Column(Float, nullable=True)
    punch_out_latitude = Column(Float, nullable=True)
    punch_out_longitude = Column(Float, nullable=True)
    punch_out_accuracy = Column(Float, nullable=True)

    # Total worked hours, daily status, and optional employee/admin remark
    hours_completed = Column(Float, nullable=True)
    status = Column(String, nullable=True)
    remark = Column(String, nullable=True)

    # Fields supporting the 15-minute punch-out correction window
    first_punch_out_time = Column(DateTime, nullable=True)
    correction_status = Column(String(50), nullable=True, default="NONE")

    # Work mode (OFFICE/WFH/CLIENT_SITE) and optional assigned client site metadata
    work_mode = Column(String(50), nullable=True, default="OFFICE")
    client_site_id = Column(Integer, nullable=True)
    client_site_name = Column(String(150), nullable=True)
