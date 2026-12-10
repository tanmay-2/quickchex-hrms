# ==============================================================================
# QUICKCHEX HRMS BACKEND - MONTHLY_SHEET_MODEL.PY
# Path: Attendance-portal/backend/app/models/monthly_sheet_model.py
# Purpose: Defines the SQLAlchemy ORM model for employee monthly task sheets and
#          the Pydantic schemas used to create and return sheet records.
# Connected Modules / Tables:
#   - Tables: monthly_sheets (FK to profile_master.id)
#   - Related Models: Profile (app.models.profile_model), DailyTask
#   - API / Modules: app.api.v1.endpoints.{admin_api, monthly_routes},
#                    app.db.init_db, app.models.__init__
# ==============================================================================

# SQLAlchemy column/constraint types, ORM relationships, declarative Base, and Pydantic BaseModel
from sqlalchemy import Column, Integer, ForeignKey, UniqueConstraint, String
from sqlalchemy.orm import relationship
from app.db.base import Base
from pydantic import BaseModel
 
# ================= DATABASE MODEL =================
# Purpose: ORM model mapping employee monthly sheets in the `monthly_sheets` table.
# Inputs/Columns: Employee ID (FK to profile_master.id), month, year, working day count, status.
# Outputs: SQLAlchemy MonthlySheet instances linked to Profile and child DailyTask records.
class MonthlySheet(Base):
    # Target database table name
    __tablename__ = "monthly_sheets"
 
    # Primary key, employee reference, billing/reporting period, and sheet status
    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("profile_master.id"), nullable=False)
    month = Column(Integer, nullable=False)
    year = Column(Integer, nullable=False)
    total_working_days = Column(Integer, default=0)
    status = Column(String(50), default="OPEN")
 
    # Enforce a single monthly sheet per employee for each month and year
    __table_args__ = (
        UniqueConstraint("employee_id", "month", "year", name="unique_employee_month"),
    )
 
    # ORM relationships to the owning employee Profile and child DailyTask entries
    employee = relationship("Profile", back_populates="sheets")
    tasks = relationship(
        "DailyTask",
        back_populates="monthly_sheet",
        cascade="all, delete-orphan"
    )
 
 
# ================= SCHEMAS =================
 
# Purpose: Pydantic input schema for creating a new monthly sheet.
# Inputs: Employee ID, month number, and year integer.
# Outputs: Validated MonthlySheetCreate schema object.
class MonthlySheetCreate(BaseModel):
    # Employee and period identifiers required to create a sheet
    employee_id: int
    month: int
    year: int
 
 
# Purpose: Pydantic output schema for serializing a monthly sheet record.
# Inputs: MonthlySheet ORM instance or matching dictionary fields.
# Outputs: Validated MonthlySheetResponse payload.
class MonthlySheetResponse(BaseModel):
    # Sheet identifiers, reporting period, working day count, and status
    id: int
    employee_id: int
    month: int
    year: int
    total_working_days: int
    status: str
 
    # Purpose: Pydantic configuration enabling attribute-based serialization from ORM models.
    class Config:
        from_attributes = True
 