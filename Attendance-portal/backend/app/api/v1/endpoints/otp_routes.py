# ==============================================================================
# QUICKCHEX HRMS BACKEND - OTP_ROUTES.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/otp_routes.py
# Purpose: FastAPI route controller for sending, verifying, and resending email OTP codes.
# Connects to:
#   - app.db.session.get_db (database session dependency)
#   - app.schemas.otp_schema (SendOtpRequest, VerifyOtpRequest, ResendOTPRequest)
#   - app.services.otp_service (create_and_store_otp, validate_otp, resend_user_otp)
#   - app.services.email_service (send_otp_email)
#   - app.repositories.otp_repo (get_latest_otp, delete_otp)
# API Routes / Endpoints:
#   • router.post('/send') -> send_otp()
#   • router.post('/verify') -> verify_otp_api()
#   • router.post('/resend-otp') -> resend_otp()
# ==============================================================================

# FastAPI, SQLAlchemy, and project schema/service/repository imports
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.otp_schema import SendOtpRequest, VerifyOtpRequest, ResendOTPRequest
from app.services.otp_service import create_and_store_otp, validate_otp, resend_user_otp
from app.services.email_service import send_otp_email
from app.repositories.otp_repo import get_latest_otp, delete_otp
 
# Router mounted under /otp for OTP authentication endpoints
router = APIRouter(prefix="/otp", tags=["OTP"])
 
 
# Route to generate and email an OTP to a user
# Purpose: Create an OTP record in the DB and send it via email; clean up if delivery fails.
# Inputs: data (SendOtpRequest with email), db (SQLAlchemy Session).
# Outputs: Confirmation message dict; raises HTTP 503 if email delivery fails.
@router.post("/send")
def send_otp(
    data: SendOtpRequest,
    db: Session = Depends(get_db)
):
    # Generate and persist a new OTP for the given email
    otp = create_and_store_otp(db, data.email)

    # Attempt to send the OTP email; if sending fails, remove the stored OTP record
    if not send_otp_email(data.email, otp):
        record = get_latest_otp(db, data.email)
        if record:
            delete_otp(db, record)
        raise HTTPException(status_code=503, detail="OTP email could not be delivered. Please try again.")

    return {"message": "OTP sent successfully"}
 
 
 
 
# Route to verify a submitted OTP code
# Purpose: Validate an email/OTP pair against stored OTP records.
# Inputs: data (VerifyOtpRequest with email and otp), db (SQLAlchemy Session).
# Outputs: Success dict if valid; raises HTTP 400 if invalid or expired.
@router.post("/verify")
def verify_otp_api(
    data: VerifyOtpRequest,
    db: Session = Depends(get_db)
):
    # Validate the OTP code through the OTP service
    is_valid = validate_otp(db, data.email, data.otp)
 
    # Reject invalid or expired OTP attempts
    if not is_valid:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired OTP code."
        )
 
    return {"message": "OTP verified successfully", "success": True}
 
 
# Route to resend an OTP code to the user's email
# Purpose: Trigger OTP regeneration and email re-delivery for an email address.
# Inputs: data (ResendOTPRequest with email), db (SQLAlchemy Session).
# Outputs: Result returned by resend_user_otp service function.
@router.post("/resend-otp")
def resend_otp(
    data: ResendOTPRequest,
    db: Session = Depends(get_db)
):
    # Call the service layer logic
    return resend_user_otp(db, email=data.email)
 
