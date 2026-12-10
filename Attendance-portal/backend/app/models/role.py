# ==============================================================================
# File: Attendance-portal/backend/app/models/role.py
# Purpose: Defines the SQLAlchemy ORM model for organization user authorization roles.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: roles
# ==============================================================================

# Import SQLAlchemy column types and shared declarative Base
from sqlalchemy import Column, Integer, String
from app.db.base import Base

# Purpose: Represent an authorization role within the organization (e.g., Admin, Manager, Employee).
# Inputs: Role name (and optional primary key ID).
# Outputs: Role ORM instance mapped to the 'roles' table.
class Role(Base):
    # Target database table name
    __tablename__ = "roles"

    # Primary key and unique role name
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True)
