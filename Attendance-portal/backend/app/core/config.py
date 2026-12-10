# ==============================================================================
# QUICKCHEX HRMS BACKEND - CONFIG.PY
# Path: Attendance-portal/backend/app/core/config.py
# Purpose: Loads environment variables and exposes core app, database, and JWT
#          security configuration for the backend.
# Connects to: .env file (via python-dotenv); imported by app.core.dependencies,
#              database setup, and authentication modules.
# ==============================================================================

# Standard library and dotenv imports for reading environment settings and generating dev secrets
import os
import secrets
from dotenv import load_dotenv

# Load variables from a local .env file into the process environment if present
load_dotenv()

# Determine runtime environment and whether production safety checks apply
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV in {"prod", "production"}

# Database connection string read from the environment
DATABASE_URL = os.getenv("DATABASE_URL", "")

# JWT signing secret; enforce a strong non-placeholder secret in production
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if IS_PRODUCTION and (
    len(SECRET_KEY) < 32
    or any(marker in SECRET_KEY.lower() for marker in ("change-this", "replace_with", "your_secret"))
):
    raise RuntimeError("Production requires SECRET_KEY to be a unique random value of at least 32 characters.")
if not SECRET_KEY:
    # Keep local development self-contained without a weak committed secret.
    # Tokens are invalidated when the development process restarts.
    SECRET_KEY = secrets.token_urlsafe(48)

# JWT signing algorithm and token/OTP expiration lifetimes
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "43200"))  # Default 30 days for uninterrupted sessions
OTP_EXPIRE_MINUTES = int(os.getenv("OTP_EXPIRE_MINUTES", "5"))
