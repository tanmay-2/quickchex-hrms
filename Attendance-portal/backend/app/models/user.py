# ==============================================================================
# QUICKCHEX HRMS BACKEND - USER.PY
# Path: Attendance-portal/backend/app/models/user.py
# Purpose: Defines the SQLAlchemy ORM model for application user login accounts.
# Connected Modules / Tables:
#   - app.db.base.Base (ORM base class)
#   - users (database table mapped by User)
# ==============================================================================

# Import SQLAlchemy column types and the shared ORM Base
from sqlalchemy import Column, Integer, String
from app.db.base import Base


# SQLAlchemy ORM model representing a user account in the 'users' table.
# Inputs/Outputs: Maps user identity, credentials, role, and designation columns to Python attributes.
class User(Base):
    # Target database table name
    __tablename__ = "users"

    # Unique identity and login credential columns
    id = Column(Integer, primary_key=True, index=True)
    empcode = Column(String, unique=True, nullable=False)
    username = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)

    # Authorization role and job designation columns
    role = Column(String, nullable=False)
    designation = Column(String)

    # Getter alias so callers can read user.emp_code interchangeably with user.empcode.
    # Inputs: self (User instance). Outputs: Employee code string.
    @property
    def emp_code(self):
        # Return the underlying empcode column value
        return self.empcode

    # Setter alias so callers can assign user.emp_code interchangeably with user.empcode.
    # Inputs: self (User instance), value (employee code string). Outputs: None.
    @emp_code.setter
    def emp_code(self, value):
        # Update the underlying empcode column value
        self.empcode = value