# ==============================================================================
# QUICKCHEX HRMS BACKEND - DOCUMENT.PY
# Path: Attendance-portal/backend/app/models/document.py
# Purpose: Defines the SQLAlchemy ORM model for storing uploaded employee
#          documents and their file metadata.
# Connected Modules / Tables:
#   - Tables: employee_documents (FK to profile_master.emp_code)
#   - Modules: app.db.base.Base, app.db.init_db, app.models.__init__,
#              app.api.v1.endpoints.document_api
# ==============================================================================

# SQLAlchemy column types, SQL server-side timestamp helper, and ORM Base
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.db.base import Base

# Purpose: ORM model mapping rows in the `employee_documents` table.
# Inputs/Columns: Employee code (FK to profile_master), file name/path, category, size, upload time.
# Outputs: SQLAlchemy EmployeeDocument instances linked to employee profiles.
class EmployeeDocument(Base):
    # Target database table name
    __tablename__ = "employee_documents"

    # Primary key and foreign-key link to the employee's profile record
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String, ForeignKey("profile_master.emp_code"), nullable=False)

    # Stored file details, document category, byte size, and upload timestamp
    file_name = Column(String, nullable=False)
    file_location = Column(String, nullable=False)
    category = Column(String, default="other_documents")
    file_size = Column(Integer, default=0)
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())