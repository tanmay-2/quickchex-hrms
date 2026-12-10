# ==============================================================================
# QUICKCHEX HRMS BACKEND - USER.PY
# Path: Attendance-portal/backend/app/schemas/user.py
# Purpose: Pydantic schemas for user registration, login, OTP verification, and user responses.
# Connected modules: app.api.v1.endpoints.users, app.services.user_service, app.models.user.
# ==============================================================================

# Import Pydantic base model/field validators and optional type helper
from pydantic import BaseModel, EmailStr, Field
from typing import Optional


# Purpose: Shared base user fields with minimum name length and email validation.
# Inputs: name, email, role.
# Outputs: Validated UserBase schema instance.
class UserBase(BaseModel):
    # User display name, validated email, and access role
    name: str = Field(..., min_length=2)
    email: EmailStr
    role: str


# Purpose: Validates payload when creating a new user account with a password.
# Inputs: name, email, password (min 6 chars), role.
# Outputs: Validated UserCreate schema instance.
class UserCreate(BaseModel):
    # User identity, email, password, and assigned role
    name: str = Field(..., min_length=2)
    email: EmailStr
    password: str = Field(..., min_length=6)
    role: str


# Purpose: Formats user account details returned by API endpoints.
# Inputs: id, name, email, role, is_active.
# Outputs: Serialized UserResponse schema instance.
class UserResponse(BaseModel):
    # User ID, name, email, nullable role, and active flag
    id: int
    name: str
    email: EmailStr
    role: str | None
    is_active: bool

    # Purpose: Enables Pydantic to read fields directly from SQLAlchemy ORM objects.
    class Config:
        from_attributes = True


# Purpose: Validates user email payload for login requests.
# Inputs: email (EmailStr).
# Outputs: Validated UserLogin schema instance.
class UserLogin(BaseModel):
    # Registered user email address
    email: EmailStr


# Purpose: Validates email and OTP code payload for OTP verification.
# Inputs: email (EmailStr), otp (str).
# Outputs: Validated VerifyOtp schema instance.
class VerifyOtp(BaseModel):
    # Registered email and submitted OTP code
    email: EmailStr
    otp: str