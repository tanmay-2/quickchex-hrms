# ==============================================================================
# QUICKCHEX HRMS BACKEND - ORGANIZATION_CALENDAR.PY
# Path: Attendance-portal/backend/app/models/organization_calendar.py
# Purpose: Defines the SQLAlchemy ORM model for the company-wide organization
#          calendar marking working days, weekly offs, and holidays.
# Connected Modules / Tables:
#   - Table: organization_calendar (mapped via app.db.base.Base)
#   - API / Services: app.models.__init__, app.api.v1.endpoints.admin_api,
#                     app.services.payroll_service
# ==============================================================================

"""
OrganizationCalendar — Centralized org-level calendar table.

Stores HOLIDAY / WEEKLY_OFF / WORKING_DAY records that apply to ALL employees.
One record per date (enforced via unique constraint on `date`).
Admin imports/manages; Employee & Manager portals read-only.
"""
# SQLAlchemy schema types, server timestamp helper, and declarative Base
from sqlalchemy import Column, Integer, String, Date, DateTime, UniqueConstraint
from sqlalchemy.sql import func
from app.db.base import Base


# Purpose: ORM model representing the company-wide `organization_calendar` table.
# Inputs/Columns: Calendar date, day status, optional holiday name and description, audit timestamps.
# Outputs: SQLAlchemy OrganizationCalendar instances with one unique row per date.
class OrganizationCalendar(Base):
    # Target database table name
    __tablename__ = "organization_calendar"

    # Primary key identifier for each calendar entry
    id = Column(Integer, primary_key=True, index=True)

    # Calendar date in YYYY-MM-DD format
    date = Column(Date, nullable=False, index=True)

    # Day status: HOLIDAY | WEEKLY_OFF | WORKING_DAY
    status = Column(String(50), nullable=False, default="WORKING_DAY")

    # Optional holiday display name (for example, "Gandhi Jayanti")
    holiday_name = Column(String(200), nullable=True)

    # Optional notes or description for the calendar entry
    description = Column(String(500), nullable=True)

    # Server-managed creation and last-updated audit timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Enforce uniqueness so each date appears at most once
    __table_args__ = (UniqueConstraint("date", name="uq_org_calendar_date"),)
