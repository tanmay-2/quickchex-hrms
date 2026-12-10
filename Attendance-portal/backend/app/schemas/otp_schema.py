# ==============================================================================
# QUICKCHEX HRMS BACKEND - OTP_SCHEMA.PY
# Path: Attendance-portal/backend/app/schemas/otp_schema.py
# Purpose: Pydantic request schemas for sending, verifying, and resending email OTPs.
# Connected modules: app.api.v1.endpoints.otp_routes, app.api.v1.endpoints.auth.
# ==============================================================================

# Import Pydantic base model and email validation type
from pydantic import BaseModel, EmailStr
 
 
# Purpose: Validates the recipient email when requesting an OTP.
# Inputs: email (EmailStr).
# Outputs: Validated SendOtpRequest schema instance.
class SendOtpRequest(BaseModel):
    # Validated recipient email address
    email: EmailStr
 
 
# Purpose: Validates the email and OTP code submitted for verification.
# Inputs: email (EmailStr), otp (str).
# Outputs: Validated VerifyOtpRequest schema instance.
class VerifyOtpRequest(BaseModel):
    # User email and submitted OTP string
    email: EmailStr
    otp: str
 
# Purpose: Validates the email payload when resending an OTP.
# Inputs: email (str).
# Outputs: Validated ResendOTPRequest schema instance.
class ResendOTPRequest(BaseModel):
    # Recipient email address string
    email: str
 