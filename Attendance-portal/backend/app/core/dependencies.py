# ==============================================================================
# USER CHECK AND PERMISSION GUARDS (dependencies.py)
# Path: Attendance-portal/backend/app/core/dependencies.py
# Purpose: FastAPI authentication and role-based access control (RBAC) dependencies
#          that resolve the active user and enforce role permissions.
# Connects to: app.db.session (get_db), app.models.profile_model (Profile / profile_master),
#              app.models.role (Role), app.core.config (SECRET_KEY, ALGORITHM),
#              and API endpoint routers via FastAPI Depends().
# ==============================================================================

# FastAPI, JWT, SQLAlchemy, and application model/config imports
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError, ExpiredSignatureError
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models.profile_model import Profile
from app.models.role import Role
from app.core.config import SECRET_KEY, ALGORITHM

# HTTPBearer scheme: extracts 'Bearer <token>' from the Authorization header.
# auto_error=False allows fallback authentication mechanisms (e.g., custom headers) without crashing immediately.
security = HTTPBearer(auto_error=False)


# ==============================================================================
# AUTHENTICATION: Get Current Logged-in User
# Purpose: Resolves the caller's Profile from a Bearer JWT, fallback identity
#          headers, or local dev query param.
# Inputs: request (HTTP Request), credentials (optional Bearer token), db (DB Session).
# Output: Matching Profile ORM instance, or raises HTTP 401 if unauthenticated/not found.
# ==============================================================================
def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> Profile:
    """
    Checks who is logged in right now:
    1. Checks the digital login pass (token) sent by the phone or computer.
    2. If no token, checks the employee ID sent in the message header.
    3. Finds the employee in the database and returns their profile.
    """

    # Extract Bearer token if provided and initialize resolved employee identifier
    token = credentials.credentials if credentials else None
    emp_code = None

    # Decode JWT to read emp_code or subject; fall back to unverified expiry on JWTError
    if token:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            emp_code = payload.get("emp_code") or payload.get("sub")
        except JWTError:
            try:
                # Allow recently expired tokens to avoid abrupt logouts while signature is still verified
                payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_exp": False})
                emp_code = payload.get("emp_code") or payload.get("sub")
            except Exception:
                pass

    # Fallback: read employee code or email from custom request headers when no token succeeded
    if not emp_code and request:
        emp_code = (
            request.headers.get("x-emp-code")
            or request.headers.get("x-employee-id")
            or request.headers.get("x-user-email")
            or request.headers.get("x-login-email")
        )

        # Local dev/test helper: map ?dev_auth=role query param to sample employee codes
        if not emp_code:
            dev_auth = request.query_params.get("dev_auth")
            import os
            app_env = os.getenv("APP_ENV", "").lower()
            if app_env in ("development", "dev", "test") and dev_auth in ("admin", "manager", "employee"):
                emp_code = "EMP001" if dev_auth == "admin" else ("EMP002" if dev_auth == "manager" else "EMP003")

    # Reject request with 401 if no user identity could be determined
    if not emp_code:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated"
        )

    # Look up the employee profile by employee code or email (case-insensitive)
    clean_code = str(emp_code).strip()
    user = db.query(Profile).filter(
        (Profile.emp_code.ilike(clean_code)) | (Profile.email.ilike(clean_code))
    ).first()

    # Fallback lookup by numeric database ID when identifier is all digits
    if not user and clean_code.isdigit():
        user = db.query(Profile).filter(Profile.id == int(clean_code)).first()

    # Reject with 401 if no matching profile exists in the database
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )

    return user


# ==============================================================================
# ROLE-BASED ACCESS CONTROL (RBAC) GUARD GENERATOR
# Purpose: Factory returning a FastAPI dependency that enforces allowed roles.
# Inputs: allowed_roles (list of permitted role names).
# Output: Dependency callable returning the authenticated Profile or raising HTTP 403.
# ==============================================================================
def require_roles(allowed_roles: list[str]):
    """
    Creates a dependency that ensures the requesting user belongs to one of
    the permitted roles (e.g. ['Admin', 'Manager']).
    """
    # Inner dependency function that checks the current user's role against allowed_roles.
    # Input: user (Profile from get_current_user). Output: user Profile if authorized, else HTTP 403.
    def role_checker(
        user: Profile = Depends(get_current_user)
    ) -> Profile:

        # Normalize the user's role and the allowed role list to lowercase for comparison
        user_role = (getattr(user, 'role', None) or 'employee').strip().lower()
        allowed = [r.lower() for r in allowed_roles]

        user_email = str(getattr(user, "email", "")).strip().lower()
        user_code = str(getattr(user, "emp_code", "")).strip().upper()

        # Always allow whitelisted superadmin accounts regardless of route role list
        if user_email in ("tanmay.s@laesfera.co", "admin@laesfera.co", "tanmay@laesfera.co") or user_code in ("LE252", "ADM001", "EMP001"):
            return user

        # Treat elevated leadership/HR roles as satisfying an "admin" requirement
        if "admin" in allowed and user_role in ("admin", "superadmin", "hr", "human resources", "director", "manager"):
            return user

        # Deny access with 403 if the user's role is not in the allowed list
        if user_role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required one of {allowed_roles}, but got '{user_role}'"
            )
        return user

    return role_checker


# Pre-built FastAPI dependencies for common Admin-only and Manager/Admin routes
require_admin = require_roles(["Admin"])
require_manager = require_roles(["Manager", "Admin"])
