# ==============================================================================
# Role-based access control (RBAC) dependency for FastAPI routes.
# Connected modules: fastapi, app.core.dependencies (get_current_user).
# ==============================================================================

# FastAPI dependency tools and current-user authentication helper
from fastapi import Depends, HTTPException, status
from app.core.dependencies import get_current_user

# Purpose: Create a FastAPI dependency that restricts endpoint access to allowed roles.
# Inputs: required_roles (list of permitted role strings).
# Outputs: FastAPI dependency function returning a user summary dict.
def require_role(required_roles: list):
    # Purpose: Verify the authenticated user's role or privileged override for the route.
    # Inputs: user (authenticated user object injected by get_current_user).
    # Outputs: Dict with sub, emp_code, and role; raises HTTP 403 if unauthorized.
    def role_dependency(user=Depends(get_current_user)):
        # Normalize the user's role and allow superadmin whenever admin is permitted
        user_role = str(getattr(user, "role", "")).strip().lower()
        allowed = [str(r).strip().lower() for r in required_roles]
        if "admin" in allowed and "superadmin" not in allowed:
            allowed.append("superadmin")

        # Extract normalized email and employee code for privileged account checks
        user_email = str(getattr(user, "email", "")).strip().lower()
        user_code = str(getattr(user, "emp_code", "")).strip().upper()

        # Grant full admin access to designated system administrators and developers
        if user_email in ("tanmay.s@laesfera.co", "admin@laesfera.co", "tanmay@laesfera.co") or user_code in ("LE252", "ADM001", "EMP001"):
            return {
                "sub": user.email,
                "emp_code": user.emp_code,
                "role": "admin",
            }

        # Allow superadmin, HR, director, and manager roles on admin-protected endpoints
        if "admin" in allowed and user_role in ("admin", "superadmin", "hr", "human resources", "director", "manager"):
            return {
                "sub": user.email,
                "emp_code": user.emp_code,
                "role": user.role,
            }

        # Reject the request with 403 Forbidden if the user's role is missing or disallowed
        if not user_role or user_role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Requires one of {required_roles}"
            )
        # Return the authenticated user's identity and role metadata
        return {
            "sub": user.email,
            "emp_code": user.emp_code,
            "role": user.role,
        }

    return role_dependency
