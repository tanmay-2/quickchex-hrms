# ==============================================================================
# File: Attendance-portal/backend/app/models/resignation.py
# Purpose: Defines the SQLAlchemy ORM model for initial employee resignation
#          requests submitted for review.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: resignation_requests
# ==============================================================================

# Import SQLAlchemy column types, SQL timestamp functions, and shared ORM Base
from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.sql import func
from app.db.base import Base

# Purpose: Represent an employee-submitted resignation request awaiting review.
# Inputs: Employee code, primary reason, proposed last working day, comments, and status.
# Outputs: ResignationRequest ORM instance mapped to the 'resignation_requests' table.
class ResignationRequest(Base):
    # Target database table name
    __tablename__ = "resignation_requests"

    # Primary key, employee code, resignation reason, proposed exit date, and status
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), nullable=False, index=True)
    primary_reason = Column(String(255), nullable=False)
    proposed_last_working_day = Column(String(50), nullable=True)
    comment = Column(Text, nullable=True)
    status = Column(String(50), default="Pending")

    # Timezone-aware creation and update timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
