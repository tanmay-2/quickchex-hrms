# ==============================================================================
# QUICKCHEX HRMS BACKEND - AUTH.PY
# Path: Attendance-portal/backend/app/schemas/auth.py
# Purpose: Pydantic request and response schemas for password login, 2FA OTP verification, password reset, and Microsoft SSO flows.
# Connects to: app/api/v1/endpoints/auth.py (/login, /verify-otp, /recover-password, /set-first-password, /sso/send-otp, /sso/direct, /token-exchange, /sso/microsoft/callback).
# Classes / Data Models:
#   • LoginRequest
#   • ResetPasswordSchema
#   • OTPVerifyRequest
#   • TokenResponse
#   • SSORequest
#   • SSOCallbackRequest
# ==============================================================================

# Import typing helper and Pydantic base classes for request/response validation.
from typing import Optional
from pydantic import BaseModel, EmailStr

# Class: LoginRequest
# Purpose: Validate email and password credentials submitted to the login endpoint.
# Inputs: email (str), password (str).
# Outputs: Validated LoginRequest instance.
class LoginRequest(BaseModel):
    # User email and plaintext password for credential verification.
    email: str
    password: str

# Class: ResetPasswordSchema
# Purpose: Validate the payload for setting a first-time password or recovering/resetting a password.
# Inputs: email (str), new_password (str).
# Outputs: Validated ResetPasswordSchema instance.
class ResetPasswordSchema(BaseModel):
    # Target account email and the new password to save.
    email: str
    new_password: str

# Class: OTPVerifyRequest
# Purpose: Validate the email and 2FA one-time passcode submitted for OTP verification.
# Inputs: email (str), otp (str).
# Outputs: Validated OTPVerifyRequest instance.
class OTPVerifyRequest(BaseModel):
    # Account email and the OTP code entered by the user.
    email: str
    otp: str

# Class: TokenResponse
# Purpose: Define the standard bearer token response shape returned after authentication.
# Inputs: access_token (str), token_type (str, defaults to 'bearer').
# Outputs: Serialized TokenResponse payload.
class TokenResponse(BaseModel):
    # Signed JWT access token and OAuth2 token type label.
    access_token: str
    token_type: str = "bearer"

# Class: SSORequest
# Purpose: Validate requests for SSO OTP dispatch, direct SSO login, or Teams bot token exchange.
# Inputs: email (str), entra_oid (Optional[str]), bot_secret (Optional[str]).
# Outputs: Validated SSORequest instance.
class SSORequest(BaseModel):
    # User email plus optional Microsoft Entra object ID and shared bot secret.
    email: str
    entra_oid: Optional[str] = None
    bot_secret: Optional[str] = None

# Class: SSOCallbackRequest
# Purpose: Validate the OAuth authorization code and redirect URI sent from the Microsoft SSO callback.
# Inputs: code (str), redirect_uri (str).
# Outputs: Validated SSOCallbackRequest instance.
class SSOCallbackRequest(BaseModel):
    # Authorization code from Microsoft and the matching OAuth redirect URI.
    code: str
    redirect_uri: str