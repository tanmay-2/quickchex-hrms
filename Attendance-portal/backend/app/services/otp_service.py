# Purpose: Handles OTP generation, storage, rate-limited validation, and email resend workflows.
# Connected modules/tables: app.repositories.otp_repo (OTP table), app.repositories.profile_repository (profile_master), app.services.email_service.

# Standard library, SQLAlchemy, FastAPI, and internal repository/service imports
import secrets
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from app.repositories.otp_repo import create_otp, get_latest_otp, delete_otp
from fastapi import HTTPException
from app.repositories.profile_repository import get_profile_by_email
from app.services.email_service import send_otp_email
 
 
# Purpose: Generate a cryptographically random 6-digit numeric OTP string.
# Inputs: None.
# Outputs: 6-digit string (100000 to 999999).
def generate_otp():
    return f"{secrets.randbelow(900000) + 100000}"
 
 
# Purpose: Create a 6-digit OTP with a 10-minute expiry and save it to the database.
# Inputs: db (Session), email (str).
# Outputs: Generated OTP string.
def create_and_store_otp(db: Session, email: str):
    otp = generate_otp()
    expires_at = datetime.utcnow() + timedelta(minutes=10)
 
    # Persist the new OTP record for this email
    create_otp(db, email, otp, expires_at)
 
    return otp
 
 
# In-memory counter of consecutive failed OTP attempts keyed by normalized email
_FAILED_ATTEMPTS = {}  # email -> int

# Purpose: Verify a user-submitted OTP with rate limiting and expiry checks, deleting it once used or expired.
# Inputs: db (Session), email (str), user_otp (str).
# Outputs: True if valid; False if missing, expired, or mismatched; raises HTTPException(429) after 5 failures.
def validate_otp(db: Session, email: str, user_otp: str):
    clean_email = str(email or "").strip().lower()
    clean_otp = str(user_otp or "").strip()

    # Enforce max 5 failed attempts per OTP cycle and invalidate the OTP if exceeded
    attempts = _FAILED_ATTEMPTS.get(clean_email, 0)
    if attempts >= 5:
        record = get_latest_otp(db, clean_email)
        if record:
            delete_otp(db, record)
        _FAILED_ATTEMPTS.pop(clean_email, None)
        raise HTTPException(
            status_code=429,
            detail="Too many incorrect OTP attempts. For security, please request a new OTP."
        )

    # Fetch the most recent OTP record for this email
    record = get_latest_otp(db, clean_email)

    if not record:
        return False

    # Reject and delete expired OTPs
    if datetime.utcnow() > record.expires_at:
        delete_otp(db, record)
        _FAILED_ATTEMPTS.pop(clean_email, None)
        return False

    # Track failed mismatch and return False
    if record.otp != clean_otp:
        _FAILED_ATTEMPTS[clean_email] = attempts + 1
        return False

    # Valid OTP: reset failure count and consume the OTP record
    _FAILED_ATTEMPTS.pop(clean_email, None)
    delete_otp(db, record)
    return True
 
# Purpose: Generate a fresh OTP for a registered user, save it, and send it asynchronously by email.
# Inputs: db (Session), email (str).
# Outputs: Dict confirmation message; raises HTTPException(404) if email is not registered.
def resend_user_otp(db: Session, email: str):
    # Ensure the email belongs to an existing user profile
    user = get_profile_by_email(db, email)
    if not user:
        raise HTTPException(status_code=404, detail="Email not registered")
 
    # Generate a new 10-minute OTP and store it
    otp_code = generate_otp()
    expires_at = datetime.utcnow() + timedelta(minutes=10)
 
    create_otp(db, email, otp_code, expires_at)
 
    # Send the email in a daemon thread so the API response returns immediately
    import threading
    def _deliver():
        try:
            send_otp_email(email, otp_code)
        except Exception as se:
            print(f"[RESEND EMAIL WARN]: {se}", flush=True)

    threading.Thread(target=_deliver, daemon=True).start()
    print(f"New OTP generated for {email}: {otp_code}")
    return {"message": "A new OTP has been sent to your email."}
 
 
 
 