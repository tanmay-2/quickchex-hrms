# ==============================================================================
# QUICKCHEX HRMS BACKEND - OTP_REPO.PY
# Path: Attendance-portal/backend/app/repositories/otp_repo.py
# Purpose: Data access repository for creating, querying, and cleaning up one-time
#          password (OTP) verification records.
# Connected Modules / Tables:
#   - app.models.otp.OTP (ORM model)
#   - otp (database table mapped by OTP)
# ==============================================================================

# Import SQLAlchemy session, datetime for expiration checks, and the OTP ORM model
from sqlalchemy.orm import Session
from datetime import datetime
from app.models.otp import OTP


# Delete all expired OTP records across all users to keep the table clean.
# Inputs: db (SQLAlchemy Session).
# Outputs: Integer count of deleted rows (returns 0 and rolls back on failure).
def purge_expired_otps(db: Session) -> int:
    """Delete all expired OTP records across all users. Returns count deleted."""
    # Remove any OTP whose expiration timestamp is earlier than current UTC time
    try:
        deleted = (
            db.query(OTP)
            .filter(OTP.expires_at < datetime.utcnow())
            .delete(synchronize_session=False)
        )
        db.commit()
        return deleted
    except Exception:
        # Roll back on database error and report zero deletions
        db.rollback()
        return 0


# Store a new OTP for an email after removing previous OTPs for that email and expired rows.
# Inputs: db (SQLAlchemy Session), email (str), otp (str), expires_at (datetime).
# Outputs: Newly created and refreshed OTP model instance.
def create_otp(db: Session, email: str, otp: str, expires_at):
    # Purge any previous OTPs for this specific email first
    try:
        db.query(OTP).filter(OTP.email == email).delete()
        db.commit()
    except Exception:
        db.rollback()

    # Also silently purge globally expired OTPs to keep table clean
    try:
        db.query(OTP).filter(OTP.expires_at < datetime.utcnow()).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()

    # Insert, commit, and refresh the new OTP record
    db_otp = OTP(email=email, otp=otp, expires_at=expires_at)
    db.add(db_otp)
    db.commit()
    db.refresh(db_otp)
    return db_otp


# Retrieve the most recently created OTP record for a given email address.
# Inputs: db (SQLAlchemy Session), email (str).
# Outputs: Latest OTP model instance for the email, or None if none exists.
def get_latest_otp(db: Session, email: str):
    # Query OTPs matching the email ordered newest-first and return the first match
    return (
        db.query(OTP)
        .filter(OTP.email == email)
        .order_by(OTP.created_at.desc())
        .first()
    )


# Delete a specific OTP record from the database if it is not None.
# Inputs: db (SQLAlchemy Session), otp_obj (OTP instance or None).
# Outputs: None.
def delete_otp(db: Session, otp_obj):
    # Skip deletion when no OTP instance was provided
    if otp_obj is None:
        return
    # Delete and commit the record, rolling back silently on failure
    try:
        db.delete(otp_obj)
        db.commit()
    except Exception:
        db.rollback()