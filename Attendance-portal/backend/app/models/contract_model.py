# ==============================================================================
# QUICKCHEX HRMS BACKEND - CONTRACT_MODEL.PY
# Path: Attendance-portal/backend/app/models/contract_model.py
# Purpose: Defines the SQLAlchemy ORM model for employment contracts and the
#          Pydantic request schemas used to create and update contract records.
# Connected Modules / Tables:
#   - Table: employment_contracts (mapped via app.db.base.Base)
#   - API Endpoints: app.api.v1.endpoints.contract_api
# ==============================================================================

# SQLAlchemy column types, date/time utilities, typing helpers, Pydantic base, and ORM Base
from sqlalchemy import Column, Integer, String, Date, Text, DateTime
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel
from app.db.base import Base

# ================= DATABASE MODEL =================
# Purpose: ORM model mapping rows in the `employment_contracts` table.
# Inputs/Columns: Contract and employee identifiers, department, type, dates, proof/agreement status, notes.
# Outputs: SQLAlchemy EmploymentContract instances persisted to PostgreSQL.
class EmploymentContract(Base):
    # Target database table name
    __tablename__ = "employment_contracts"

    # Primary key and unique contract/employee identifiers
    id = Column(Integer, primary_key=True, index=True)
    contract_code = Column(String(50), unique=True, index=True, nullable=False)
    emp_code = Column(String(50), index=True, nullable=False)
    employee_name = Column(String(100), nullable=False)

    # Department, contract classification, and contract validity dates
    department = Column(String(100), nullable=True, default="Operations")
    contract_type = Column(String(100), nullable=False, default="Permanent Employment Contract")
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    # Document tracking statuses, optional notes, and creation timestamp
    approval_proof = Column(String(50), nullable=False, default="pending")  # pending, uploaded
    agreement = Column(String(50), nullable=False, default="pending")  # pending, uploaded
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

# ================= PYDANTIC SCHEMAS =================
# Purpose: Pydantic schema for creating a new employment contract (supports snake_case and camelCase keys).
# Inputs: Optional employee, contract type, date, document status, and note strings from request JSON.
# Outputs: Validated ContractCreate schema object.
class ContractCreate(BaseModel):
    # Employee and contract classification fields (snake_case and camelCase aliases)
    emp_code: Optional[str] = None
    employee_name: Optional[str] = None
    employeeName: Optional[str] = None
    department: Optional[str] = None
    contract_type: Optional[str] = None
    contractType: Optional[str] = None

    # Contract period dates, document statuses, and optional notes
    start_date: Optional[str] = None
    startDate: Optional[str] = None
    end_date: Optional[str] = None
    endDate: Optional[str] = None
    approval_proof: Optional[str] = None
    approvalProof: Optional[str] = None
    agreement: Optional[str] = None
    notes: Optional[str] = None

# Purpose: Pydantic schema for updating an existing employment contract's status, dates, or notes.
# Inputs: Optional document status, start/end date, and note strings from request JSON.
# Outputs: Validated ContractUpdate schema object.
class ContractUpdate(BaseModel):
    # Updatable document statuses, contract dates, and notes
    approval_proof: Optional[str] = None
    approvalProof: Optional[str] = None
    agreement: Optional[str] = None
    start_date: Optional[str] = None
    startDate: Optional[str] = None
    end_date: Optional[str] = None
    endDate: Optional[str] = None
    notes: Optional[str] = None
