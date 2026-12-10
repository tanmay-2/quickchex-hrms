# ==============================================================================
# File: Attendance-portal/backend/app/models/policy_model.py
# Purpose: Defines the SQLAlchemy ORM model and Pydantic request/response schemas
#          for managing company and HR policy documents.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: policies
# ==============================================================================

# Import SQLAlchemy column types, date helpers, Pydantic BaseModel, and shared ORM Base
from sqlalchemy import Column, Integer, String, Date
from datetime import date
from typing import Optional
from pydantic import BaseModel
from app.db.base import Base  # Shared SQLAlchemy declarative base

# Purpose: Represent a company policy record stored in the database.
# Inputs: Policy metadata, file path, versioning, and publication status columns.
# Outputs: Policy ORM instance mapped to the 'policies' table.
class Policy(Base):
    # Target database table name
    __tablename__ = "policies"

    # Primary key, policy title, target department, description, and document path
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    department = Column(String)
    description = Column(String)
    created_date = Column(Date, default=date.today)
    file_path = Column(String)

    # Policy category, publication/update dates, version number, and status
    category = Column(String(100), nullable=False, default="General")
    publish_date = Column(String(20), nullable=True)
    updated_date = Column(String(20), nullable=True)
    version_number = Column(String(30), nullable=False, default="1.0")
    status = Column(String(30), nullable=False, default="Published")

# Purpose: Validate incoming JSON fields when creating a policy record.
# Inputs: Policy name, department, and optional description (file_path is uploaded separately).
# Outputs: Validated PolicyCreate Pydantic model.
class PolicyCreate(BaseModel):
    # Required policy metadata and optional summary description
    name: str
    department: str
    description: Optional[str] = None
    # file_path is usually handled separately during upload

# Purpose: Serialize policy records returned by API endpoints.
# Inputs: Policy ORM attributes or dictionary values.
# Outputs: PolicyResponse Pydantic model for JSON API responses.
class PolicyResponse(BaseModel):
    # Core policy fields and file reference
    id: int
    name: str
    department: str
    description: Optional[str]
    created_date: date
    file_path: Optional[str]

    # Versioning and publication metadata
    category: str = "General"
    publish_date: Optional[str] = None
    updated_date: Optional[str] = None
    version_number: str = "1.0"
    status: str = "Published"

    # Purpose: Configure Pydantic to read values directly from ORM model attributes.
    # Inputs: None (class-level configuration).
    # Outputs: Enables attribute-based model conversion.
    class Config:
        # Allow loading directly from SQLAlchemy model instances
        from_attributes = True
