# ==============================================================================
# QUICKCHEX HRMS BACKEND - OTP.PY
# Path: Attendance-portal/backend/app/models/otp.py
# Purpose: Defines the SQLAlchemy ORM model for storing email one-time
#          passwords (OTPs) and their expiration timestamps.
# Connected Modules / Tables:
#   - Table: otp (mapped via app.db.base.Base)
#   - Modules: app.repositories.otp_repo, app.db.init_db, app.models.__init__
# ==============================================================================

# SQLAlchemy column types, datetime utility, and declarative Base
from sqlalchemy import Column, Integer, String, DateTime
from datetime import datetime
from app.db.base import Base


# Purpose: ORM model mapping email verification OTP records in the `otp` table.
# Inputs/Columns: Target email address, OTP code string, expiration time, creation timestamp.
# Outputs: SQLAlchemy OTP instances used for verification and cleanup.
class OTP(Base):
    # Target database table name
    __tablename__ = "otp"

    # Primary key, target email, OTP code, and expiration/creation timestamps
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True)
    otp = Column(String)
    expires_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)