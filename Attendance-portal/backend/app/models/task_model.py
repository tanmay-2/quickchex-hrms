# ==============================================================================
# File: Attendance-portal/backend/app/models/task_model.py
# Purpose: Defines the SQLAlchemy ORM model for daily employee task records
#          attached to monthly attendance sheets.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: daily_tasks
#   - Foreign key to: monthly_sheets.id (cascade delete)
#   - Relationship: MonthlySheet (back_populates="tasks")
# ==============================================================================

# Import SQLAlchemy column/relationship types, date helper, and shared ORM Base
from sqlalchemy import Column, Integer, String, Date, ForeignKey
from sqlalchemy.orm import relationship
from datetime import date
from app.db.base import Base
 
 
# Purpose: Represent a daily task log entry linked to an employee's monthly sheet.
# Inputs: Monthly sheet foreign key, task date, title, description, status, and designation.
# Outputs: DailyTask ORM instance mapped to the 'daily_tasks' table.
class DailyTask(Base):
    # Target database table name
    __tablename__ = "daily_tasks"
 
    # Primary key identifier
    id = Column(Integer, primary_key=True, index=True)
 
    # Foreign key linking each task to its parent monthly sheet (deletes on parent removal)
    monthly_sheet_id = Column(
        Integer,
        ForeignKey("monthly_sheets.id", ondelete="CASCADE"),
        nullable=False
    )
 
    # Task date, title, description, legacy DB-only status, and optional designation
    task_date = Column(Date, nullable=False, default=date.today)
 
    task_title = Column(String(255), nullable=False)
 
    description = Column(String(1000), nullable=True)
 
    # Kept in database schema for compatibility; unused in UI
    status = Column(String(50), default="COMPLETED", nullable=True)
 
    designation = Column(String(100), nullable=True)
 
    # Bidirectional ORM relationship back to the parent MonthlySheet
    monthly_sheet = relationship(
        "MonthlySheet",
        back_populates="tasks"
    )
 