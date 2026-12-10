# ==============================================================================
# QUICKCHEX HRMS BACKEND - PROFILE_SCHEMA.PY
# Path: Attendance-portal/backend/app/schemas/profile_schema.py
# Purpose: Pydantic schemas for updating employee profiles and listing team members.
# Connected modules: app.api.v1.endpoints.profile_api, app.models.profile_model (Profile).
# ==============================================================================

# Import Pydantic base model/validator, typing helpers, and date type
from pydantic import BaseModel, validator
from typing import Optional, Any
from datetime import date

# Purpose: Validates partial employee profile update payloads across personal, job, statutory, and contact fields.
# Inputs: Any subset of profile fields (extra fields are also accepted).
# Outputs: Validated ProfileUpdateSchema with empty strings normalized to None.
class ProfileUpdateSchema(BaseModel):

    # Personal identity, contact, family, and residential address fields
    emp_code: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None

    mobile: Optional[str] = None
    phone: Optional[str] = None
    mobile_no: Optional[str] = None
    gender: Optional[str] = None
    dob: Optional[Any] = None
    marital_status: Optional[str] = None
    blood_group: Optional[str] = None
    pan: Optional[str] = None
    aadhar: Optional[str] = None

    father_name: Optional[str] = None
    mother_name: Optional[str] = None
    family_contact: Optional[str] = None

    address1: Optional[str] = None
    address2: Optional[str] = None
    country: Optional[str] = None
    state: Optional[str] = None
    city: Optional[str] = None
    pincode: Optional[str] = None

    # Employment dates, job status, reporting hierarchy, and role metadata
    joining_date: Optional[Any] = None
    joined: Optional[Any] = None
    employment_type: Optional[str] = None
    type: Optional[str] = None
    skill_level: Optional[str] = None

    emp_effective_from: Optional[Any] = None
    emp_effective_to: Optional[Any] = None
    confirmation_due: Optional[Any] = None
    confirmation_date: Optional[Any] = None

    employment_status: Optional[str] = None
    status: Optional[str] = None

    job_effective_from: Optional[Any] = None
    job_effective_to: Optional[Any] = None

    location: Optional[str] = None
    designation: Optional[str] = None
    department: Optional[str] = None
    reporting_supervisor: Optional[str] = None

    role: Optional[str] = None
    about: Optional[str] = None

    # Statutory compliance flags and tax regime fields
    pf_applicable: Optional[bool] = None
    esic_applicable: Optional[bool] = None
    pt_applicable: Optional[bool] = None
    lwf_applicable: Optional[bool] = None
    it_applicable: Optional[bool] = None
    gratuity_applicable: Optional[bool] = None
    nps_applicable: Optional[bool] = None

    pran_number: Optional[str] = None
    tax_regime: Optional[str] = None

    tax_regime_updated_at: Optional[Any] = None
    tax_updated_by: Optional[str] = None

    decimal_rates_allowed: Optional[bool] = None
    tax_no_on_pan: Optional[bool] = None

    

    # Extra contact, address, and emergency contact fields
    # Note: blood_group is also declared in the personal section above
    blood_group: Optional[str] = None
    personal_email: Optional[str] = None
    current_address: Optional[str] = None
    permanent_address: Optional[str] = None
    emergency_name: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_relation: Optional[str] = None
    emergency_phone: Optional[str] = None
    emergency_contact_phone: Optional[str] = None

    # Purpose: Allows extra fields in the payload so flexible frontend forms do not fail validation.
    class Config:
        extra = "allow"

    # Purpose: Pre-validator that normalizes empty string inputs to None across all fields.
    # Inputs: cls (schema class), v (raw incoming field value).
    # Outputs: None if v is "", otherwise the original value.
    @validator("*", pre=True)
    def empty_to_none(cls, v):
        # Convert blank form strings to None so optional fields stay unset
        if v == "":
            return None
        return v
    

# Purpose: Formats a compact summary of a reporting team member for manager/team endpoints.
# Inputs: emp_code, first_name, last_name, designation, mobile_no.
# Outputs: Serialized TeamMemberResponse schema instance.
class TeamMemberResponse(BaseModel):
    # Basic employee identity, role title, and phone number
    emp_code: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    designation: Optional[str] = None
    mobile_no: Optional[str] = None

    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True