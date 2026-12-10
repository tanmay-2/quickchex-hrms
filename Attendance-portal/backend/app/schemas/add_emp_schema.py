# ==============================================================================
# QUICKCHEX HRMS BACKEND - ADD_EMP_SCHEMA.PY
# Path: Attendance-portal/backend/app/schemas/add_emp_schema.py
# Purpose: Pydantic request schema for onboarding a new employee.
# Connects to: app/api/v1/endpoints/add_emp_api.py (POST /add-emp) and app/services/profile_service.py (add_employee).
# Classes / Data Models:
#   • AddEmployeeSchema
# ==============================================================================

# Import Pydantic base classes, typing helpers, and date type for field validation.
from pydantic import BaseModel, EmailStr
from typing import Optional, Union
from datetime import date

# Class: AddEmployeeSchema
# Purpose: Validate the incoming payload when an admin or manager creates a new employee profile.
# Inputs: Employee identity, login, contact, job, compensation, and reporting manager fields.
# Outputs: Validated AddEmployeeSchema instance consumed by the onboarding endpoint and service.
class AddEmployeeSchema(BaseModel):
    # Core employee identifier, display name components, and default initial password.
    emp_code: str
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    name: Optional[str] = None
    password: Optional[str] = "Admin@123"
    # Contact details and role assignment.
    email: str
    mobile: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = "employee"
    # Department, designation, employment type aliases, and work location.
    department: Optional[str] = None
    designation: Optional[str] = None
    employment_type: Optional[str] = "Full-time"
    type: Optional[str] = "Full-time"
    location: Optional[str] = "Mumbai, IN"
    # Joining date aliases and optional profile bio.
    joining_date: Optional[Union[date, str]] = None
    joined: Optional[Union[date, str]] = None
    about: Optional[str] = None
    # Compensation fields (salary, monthly gross, and annual CTC).
    salary: Optional[float] = None
    monthly_gross: Optional[float] = None
    annual_ctc: Optional[float] = None
    # Reporting manager / supervisor identifiers.
    reporting_supervisor: Optional[str] = None
    manager: Optional[str] = None
    manager_code: Optional[str] = None