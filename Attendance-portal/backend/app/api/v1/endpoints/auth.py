# ==============================================================================
# QUICKCHEX HRMS BACKEND - AUTH.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/auth.py
# Purpose: FastAPI authentication router handling password login, 2FA OTP verification/resend, password reset, Microsoft Azure SSO, and bot token-exchange.
# Connects to: app/services/auth_service.py, app/services/otp_service.py, app/core/{dependencies,security}.py, app/models/{profile_model,user}.py, and app/schemas/{auth,otp_schema}.py.
# API Routes / Endpoints:
#   • POST /recover-password -> recover_password()
#   • POST /set-first-password -> set_first_password()
#   • POST /login -> login()
#   • POST /verify-otp -> verify_otp()
#   • POST /resend-otp -> resend_otp()
#   • POST /sso/send-otp -> sso_send_otp_route()
#   • POST /sso/direct, /token-exchange -> sso_direct_route()
#   • GET/POST /sso/microsoft/* -> OAuth URL, callback, logout URL
# ==============================================================================

# Import FastAPI core types, constant-time secret comparison (hmac), os, and SQLAlchemy Session.
from fastapi import APIRouter, Depends, HTTPException, status, Request
import hmac
import os
from sqlalchemy.orm import Session
# Import Profile ORM model, DB dependency, and Pydantic auth request schemas.
from app.models.profile_model import Profile
from app.db.session import get_db
from app.schemas.auth import (
    LoginRequest,
    OTPVerifyRequest,
    ResetPasswordSchema,
    SSORequest,
    SSOCallbackRequest
)
# Import authentication and Microsoft SSO service functions.
from app.services.auth_service import (
    login_user,
    verify_user_otp,
    reset_user_password,
    sso_send_otp,
    get_microsoft_sso_url,
    handle_microsoft_sso_callback
)
# Import current-user JWT dependency, password hasher, and OTP resend service/schema.
from app.core.dependencies import get_current_user
from app.core.security import hash_password
from app.services.otp_service import resend_user_otp
from app.schemas.otp_schema import ResendOTPRequest

# Instantiate auth router mounted by api.py under /api/v1/auth.
router = APIRouter()


# ==============================================================================
# HELPER: _update_authenticated_password
# Purpose: Validate password length/policy, hash new password, sync across Profile and User tables, and clear must_change_password.
# Inputs: db (Session), user (Profile), new_password (str).
# Outputs: Success confirmation dictionary with email, emp_code, and must_change_password=False.
# ==============================================================================
def _update_authenticated_password(db: Session, user: Profile, new_password: str):
    """
    Saves a new password for the user safely:
    1. Makes sure the password has at least 6 letters/numbers.
    2. Makes sure they do not use the simple starting password 'Welcome@123'.
    3. Scrambles and locks the password so nobody can see it in plain text.
    4. Saves it into the database.
    """
    # Step 1: Reject blank passwords or passwords shorter than 6 characters.
    new_pwd = new_password.strip()
    if not new_pwd or len(new_pwd) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 6 characters long."
        )

    # Step 2: Disallow keeping the default onboarding password 'Welcome@123'.
    if new_pwd in ["Welcome@123"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot be the default password 'Welcome@123'. Please choose a unique password."
        )

    # Step 3: Hash new password and update profile_master fields.
    hashed_new_pwd = hash_password(new_pwd)
    user.password_hash = hashed_new_pwd
    user.must_change_password = False

    # Step 4: Mirror the updated password hash into the legacy users table if matching rows exist.
    from app.models.user import User
    user_records = db.query(User).filter(
        (User.empcode.ilike(user.emp_code)) | (User.email.ilike(user.email))
    ).all()
    for user_record in user_records:
        user_record.password = hashed_new_pwd

    # Step 5: Commit changes and refresh the Profile ORM instance.
    db.commit()
    db.refresh(user)
    return {
        "message": "Password updated successfully",
        "email": user.email,
        "emp_code": user.emp_code,
        "must_change_password": False
    }


# ==============================================================================
# HELPER: _require_matching_user
# Purpose: Ensure the authenticated user only modifies their own account (by email or emp_code).
# Inputs: user (Profile), identifier (str email or emp_code from request).
# Outputs: None (raises HTTP 403 Forbidden if identifier belongs to another user).
# ==============================================================================
def _require_matching_user(user: Profile, identifier: str):
    """Makes sure a user can only change their own password, not anyone else's account."""
    clean_identifier = identifier.strip().casefold()
    allowed_identifiers = {
        value.casefold()
        for value in (user.email, user.emp_code)
        if value
    }
    if clean_identifier not in allowed_identifiers:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only change the password for your own account."
        )


# ==============================================================================
# ENDPOINT: recover_password
# Purpose: Allow an authenticated user to change/recover their own password.
# Inputs: request (ResetPasswordSchema), current_user (Profile), db (Session).
# Outputs: Updated password confirmation JSON.
# ==============================================================================
@router.post("/recover-password")
def recover_password(
    request: ResetPasswordSchema,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Allows an authenticated user to reset their password after verifying identity."""
    _require_matching_user(current_user, request.email)
    return _update_authenticated_password(db, current_user, request.new_password)


# ==============================================================================
# ENDPOINT: set_first_password
# Purpose: Force first-time users to replace Welcome@123 before normal portal usage.
# Inputs: request (ResetPasswordSchema), current_user (Profile), db (Session).
# Outputs: Updated password confirmation JSON.
# ==============================================================================
@router.post("/set-first-password")
def set_first_password(
    request: ResetPasswordSchema,
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Forces employees to change their temporary 'Welcome@123' password on initial login."""
    _require_matching_user(current_user, request.email)
    return _update_authenticated_password(db, current_user, request.new_password)


# ==============================================================================
# ENDPOINT: login (Step 1: Credentials Verification + OTP Dispatch)
# Purpose: Verify email/emp_code and password, then trigger 6-digit OTP email.
# Inputs: data (LoginRequest), db (Session).
# Outputs: OTP challenge response dictionary from login_user.
# ==============================================================================
@router.post("/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):
    """
    Validates user email/emp_code and password:
    - If valid, generates a 6-digit OTP code, emails it via Microsoft Graph,
      and returns an OTP challenge requiring 2FA verification.
    """
    return login_user(
        db=db,
        email=data.email,
        password=data.password
    )


# ==============================================================================
# ENDPOINT: verify_otp (Step 2: 2FA Verification & JWT Issuance)
# Purpose: Validate the 6-digit OTP and issue a signed JWT bearer token.
# Inputs: data (OTPVerifyRequest), db (Session).
# Outputs: JWT access_token and user profile payload from verify_user_otp.
# ==============================================================================
@router.post("/verify-otp")
def verify_otp(data: OTPVerifyRequest, db: Session = Depends(get_db)):
    """
    Validates the 6-digit OTP entered by the employee:
    - If valid and not expired (10-minute window), issues a signed JWT Bearer Token.
    """
    return verify_user_otp(db, data.email, data.otp)


# ==============================================================================
# ENDPOINT: resend_otp
# Purpose: Issue a fresh 6-digit OTP email when requested by the login screen.
# Inputs: data (ResendOTPRequest), db (Session).
# Outputs: Status payload from resend_user_otp.
# ==============================================================================
@router.post("/resend-otp")
def resend_otp(data: ResendOTPRequest, db: Session = Depends(get_db)):
    """Generates a fresh 6-digit OTP and dispatches a new email to the user."""
    return resend_user_otp(db, email=data.email)


# ==============================================================================
# ENDPOINTS: sso_send_otp_route, sso_direct_route, Microsoft OAuth2 URL/Callback/Logout
# Purpose: Support OTP-based SSO, secret-authenticated bot token exchange (Teams/AI Cogni), and Azure AD OAuth2 login/logout.
# ==============================================================================
@router.post("/sso/send-otp")
def sso_send_otp_route(data: SSORequest, db: Session = Depends(get_db)):
    """Generates an SSO OTP challenge for organizational corporate emails."""
    return sso_send_otp(db, data.email)


# Function: sso_direct_route
# Purpose: Issue an employee JWT directly for authorized bots (Teams/AI Cogni) via X-Bot-Api-Secret/bot_secret, or fall back to email OTP for browser /sso/direct calls.
# Inputs: data (SSORequest), request (Request), db (Session).
# Outputs: JWT bearer response for bots or OTP challenge response for browsers.
@router.post("/sso/direct")
@router.post("/token-exchange")
def sso_direct_route(data: SSORequest, request: Request, db: Session = Depends(get_db)):
    """
    Direct SSO & Token Exchange entrypoint:
    1. Machine-to-Machine Bot Authentication: When X-Bot-Api-Secret (or body bot_secret)
       is supplied, or /token-exchange is called, validates the secret and returns an
       employee-scoped HRMS JWT immediately without sending an OTP email. Invalid or
       missing bot secrets fail closed with 401 Unauthorized.
    2. Interactive Browser User (/sso/direct without bot secret): Dispatches a 6-digit OTP challenge.
    """
    header_secret = request.headers.get("x-bot-api-secret")
    body_secret = data.bot_secret
    is_token_exchange = request.url.path.rstrip("/").endswith("/token-exchange")
    bot_secret_attempted = (header_secret is not None) or (body_secret is not None) or is_token_exchange

    # Enforce constant-time bot secret validation whenever a bot endpoint or secret is invoked.
    if bot_secret_attempted:
        raw_secret = header_secret if (header_secret is not None and header_secret.strip()) else body_secret
        candidate = (raw_secret or "").strip()
        valid_secrets = [
            s.strip()
            for s in (
                os.getenv("BOT_API_SECRET"),
                os.getenv("BOT_APP_PASSWORD"),
            )
            if s and s.strip()
        ]
        is_valid = bool(candidate) and any(
            hmac.compare_digest(candidate, vs) for vs in valid_secrets
        )
        if not is_valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing bot API secret.",
            )

        # Look up employee profile by email first, falling back to emp_code if no '@' is given.
        from app.core.security import create_access_token
        clean_email = data.email.strip()
        user = (
            db.query(Profile)
            .filter(Profile.email.ilike(clean_email))
            .order_by(Profile.id.asc())
            .first()
        )
        if not user and "@" not in clean_email:
            user = (
                db.query(Profile)
                .filter(Profile.emp_code.ilike(clean_email))
                .order_by(Profile.id.asc())
                .first()
            )
        if not user:
            raise HTTPException(
                status_code=404,
                detail=f"Employee profile for email or code '{clean_email}' not found in HRMS"
            )

        # Mint a 24-hour signed JWT scoped to the resolved employee.
        role_clean = (user.role or "employee").strip().lower()
        display_name = (
            f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email
        )
        token = create_access_token({
            "sub": user.email,
            "role": role_clean,
            "emp_code": user.emp_code,
        })
        return {
            "access_token": token,
            "token_type": "bearer",
            "emp_code": user.emp_code,
            "email": user.email,
            "role": role_clean,
            "user_name": display_name,
            "expires_in": 86400
        }

    # Interactive browser users without bot credentials fall back to email OTP verification.
    return sso_send_otp(db, data.email)


# Function: sso_microsoft_url_route
# Purpose: Generate the Microsoft Entra ID (Azure AD) OAuth2 authorize URL for frontend redirect.
# Inputs: redirect_uri (str callback URL).
# Outputs: Authorize URL dictionary from get_microsoft_sso_url.
@router.get("/sso/microsoft/url")
def sso_microsoft_url_route(redirect_uri: str = "http://localhost:5173/login"):
    """Returns the official Microsoft Azure Active Directory OAuth2 login redirect URL."""
    return get_microsoft_sso_url(redirect_uri)


# Function: sso_microsoft_callback_route
# Purpose: Exchange Microsoft OAuth authorization code for employee profile lookup and HRMS JWT issuance.
# Inputs: data (SSOCallbackRequest with code and redirect_uri), db (Session).
# Outputs: Login session dictionary from handle_microsoft_sso_callback.
@router.post("/sso/microsoft/callback")
def sso_microsoft_callback_route(data: SSOCallbackRequest, db: Session = Depends(get_db)):
    """Exchanges Microsoft authorization code for access tokens, matches profile, and logs user in."""
    return handle_microsoft_sso_callback(db, data.code, data.redirect_uri)


# Function: sso_microsoft_logout_url_route
# Purpose: Build the Microsoft 365 single sign-out URL with post-logout frontend redirect.
# Inputs: redirect_uri (str destination after Microsoft sign-out).
# Outputs: Dictionary containing logout_url and tenant_id.
@router.get("/sso/microsoft/logout-url")
def sso_microsoft_logout_url_route(redirect_uri: str = "http://localhost:5173/login"):
    """Returns official Microsoft 365 logout endpoint URL to clear enterprise SSO session."""
    import os
    tenant_id = os.getenv("TENANT_ID") or os.getenv("OUTLOOK_TENANT_ID") or "b292bf8e-4b06-4865-b248-a1d099b8c151"
    return {
        "logout_url": f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/logout?post_logout_redirect_uri={redirect_uri}",
        "tenant_id": tenant_id
    }
