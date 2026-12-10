# ==============================================================================
# File: Attendance-portal/backend/app/models/regularization.py
# Purpose: Defines the SQLAlchemy ORM model for employee attendance regularization
#          requests and their two-level (manager and admin) approval workflow.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: regularizations
# ==============================================================================

# Import SQLAlchemy column types, Python date helper, and shared ORM Base
from sqlalchemy import Column, Integer, String, Date, DateTime
from datetime import date
from app.db.base import Base

# Purpose: Represent an attendance regularization request and its two-level approval state.
# Inputs: Employee identifier, target date, requested in/out times, and approval fields.
# Outputs: Regularization ORM instance mapped to the 'regularizations' table.
class Regularization(Base):
    # Target database table name
    __tablename__ = "regularizations"

    # Primary key and employee code
    id = Column(Integer, primary_key=True, index=True)
   
    emp_code = Column(String, index=True)
   
    # Request submission date and attendance date being regularized
    request_date = Column(Date, default=date.today)
    target_date = Column(Date, nullable=False)
   
    # Requested clock-in and clock-out timestamps
    issued_for_in_time = Column(DateTime, nullable=True)
    issued_for_out_time = Column(DateTime, nullable=True)
   
    # Employee reason and legacy single-level status field
    comment = Column(String, nullable=True)
    status = Column(String, default="PENDING_MANAGER")

    # Two-level approval workflow statuses and participant identifiers
    overall_status = Column(String, default="PENDING_MANAGER")
    manager_status = Column(String, default="PENDING")
    admin_status = Column(String, default="PENDING")
    employee_id = Column(String, nullable=True)
    employee_name = Column(String, nullable=True)
    manager_id = Column(String, nullable=True)
    manager_name = Column(String, nullable=True)
    approval_level = Column(Integer, default=1)

    # Manager review action, reviewer metadata, comment, and rejection reason
    manager_action = Column(String, nullable=True)
    manager_reviewed_by = Column(String, nullable=True)
    manager_reviewed_at = Column(DateTime, nullable=True)
    manager_comment = Column(String, nullable=True)
    manager_rejection_reason = Column(String, nullable=True)

    # Admin review action, reviewer metadata, comment, and rejection reason
    admin_action = Column(String, nullable=True)
    admin_reviewed_by = Column(String, nullable=True)
    admin_reviewed_at = Column(DateTime, nullable=True)
    admin_comment = Column(String, nullable=True)
    admin_rejection_reason = Column(String, nullable=True)

    # Workflow submission and record audit timestamps
    submitted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)