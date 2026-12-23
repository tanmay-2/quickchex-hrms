# ==============================================================================
# QUICKCHEX HRMS BACKEND - REGULARIZATION_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/regularization_api.py
# Purpose: FastAPI route controller for attendance regularization submission,
#          listing, admin approval/rejection, status updates, and deletion.
# Connects to: app.db.session (get_db), app.core.dependencies (get_current_user,
#              SECRET_KEY, ALGORITHM), app.services.regularization_service,
#              app.api.v1.endpoints.attendance_api (_resolve_emp_code),
#              app.services.attendance_service (safe_parse_date, safe_parse_datetime),
#              app.models.profile_model (Profile / profile_master), and
#              regularizations tables in the database.
# API Routes / Endpoints:
#   • router.post('/') / router.post('') / router.post('/apply') -> apply_regularization()
#   • router.get('/me') -> my_regularization_requests()
#   • router.get('/all') -> all_requests()
#   • router.get('/admin/all') -> all_requests_admin()
#   • router.put('/{req_id}/approve') / router.post('/{req_id}/approve') -> approve_regularization_endpoint()
#   • router.put('/{req_id}/reject') / router.post('/{req_id}/reject') -> reject_regularization_endpoint()
#   • router.put('/{req_id}/status') -> change_request_status()
#   • router.delete('/{req_id}') -> delete_regularization_request()
# ==============================================================================

# FastAPI, SQLAlchemy, typing, and datetime imports
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional
import datetime

# Internal database, auth, and regularization service imports
from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.services import regularization_service

# Router mounted under /regularization for attendance correction workflows
router = APIRouter(prefix="/regularization", tags=["Regularization"])

# Submits a new attendance regularization request for the resolved employee.
# Inputs: request (HTTP Request with JSON body for date/in_time/out_time/reason), db (Session).
# Output: JSON dict with submission status, message, and created request data.
@router.post("/")
@router.post("")
@router.post("/apply")
async def apply_regularization(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Level 1: Employee submits regularization request in PENDING_MANAGER status.
    """
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    # Parse JSON body safely; fall back to empty dict if body is missing/malformed
    try:
        body = await request.json()
    except Exception:
        body = {}

    # Resolve employee code from auth headers/token or request body
    emp_code = _resolve_emp_code(request, db, body) or body.get("emp_code")
    if not emp_code:
        raise HTTPException(status_code=401, detail="Employee identity is required to submit a regularization request.")

    # Parse target attendance date (defaults to today if omitted)
    raw_date = body.get("target_date") or body.get("date") or body.get("attendanceDate")
    from app.services.attendance_service import safe_parse_date, safe_parse_datetime
    target_d = safe_parse_date(raw_date) or datetime.date.today()

    # Accept multiple frontend field aliases for requested check-in and check-out times
    raw_in = body.get("requested_check_in") or body.get("requestedCheckIn") or body.get("issued_for_in_time") or body.get("in_time") or body.get("inTime") or body.get("checkIn")
    raw_out = body.get("requested_check_out") or body.get("requestedCheckOut") or body.get("issued_for_out_time") or body.get("out_time") or body.get("outTime") or body.get("checkOut")

    # Combines a time/datetime string with target_date to produce a full datetime object.
    # Inputs: val (str or None), t_date (datetime.date). Output: datetime.datetime or None.
    def parse_time_with_date(val, t_date):
        if not val or val in ("—", "-"):
            return None
        parsed_dt = safe_parse_datetime(val)
        if parsed_dt:
            return datetime.datetime.combine(t_date, parsed_dt.time())
        val_str = str(val).strip()
        # Try common 12-hour and 24-hour time formats
        for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M:%S", "%H:%M"):
            try:
                t_obj = datetime.datetime.strptime(val_str, fmt).time()
                return datetime.datetime.combine(t_date, t_obj)
            except Exception:
                pass
        return None

    in_time = parse_time_with_date(raw_in, target_d)
    out_time = parse_time_with_date(raw_out, target_d)
    comment = str(body.get("comment") or body.get("reason") or body.get("issue") or "").strip()

    # Persist regularization request via service and map errors to HTTP status codes
    try:
        res = regularization_service.submit_regularization(
            db=db,
            emp_code=emp_code,
            target_date=target_d,
            in_time=in_time,
            out_time=out_time,
            comment=comment
        )
        return {
            "status": "success",
            "message": "Regularization request submitted successfully. Awaiting manager approval.",
            "data": res,
            **res
        }
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Returns all regularization requests submitted by the current employee.
# Inputs: request (Request), db (Session). Output: List of regularization request dicts.
@router.get("/me")
def my_regularization_requests(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Fetches all regularization requests submitted by this employee.
    """
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    emp_code = _resolve_emp_code(request, db) or "EMP001"
    return regularization_service.get_my_regularizations(db, emp_code)


# Lists regularization requests for a supervisor's team, falling back to all requests.
# Inputs: request (Request), limit (optional int), offset (optional int), db (Session).
# Output: List of regularization request dicts.
@router.get("/all")
def all_requests(
    request: Request = None,
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Fetches regularization requests for team leader or manager.
    """
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    emp_code = _resolve_emp_code(request, db) if request else None

    # Filter by supervisor's team first if an employee code is resolved and has team records
    if emp_code:
        team_regs = regularization_service.get_all_regularizations_admin(db, supervisor_code=emp_code, limit=limit, offset=offset)
        if team_regs:
            return team_regs
    return regularization_service.get_all_regularizations_admin(db, limit=limit, offset=offset)


# Admin endpoint returning all regularization requests across the organization.
# Inputs: limit (optional int), offset (optional int), db (Session). Output: List of regularization dicts.
@router.get("/admin/all")
def all_requests_admin(
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Admin endpoint: fetches all regularization requests across all employees.
    """
    return regularization_service.get_all_regularizations_admin(db, limit=limit, offset=offset)


# Verifies an admin Bearer JWT (if present) and returns the approver's display name.
# Inputs: request (Request), db (Session). Output: str approver name; raises HTTP 403 for non-admin roles.
def _resolve_admin_user(request: Request, db: Session) -> str:
    from app.models.profile_model import Profile
    auth_h = request.headers.get("authorization", "")
    admin_name = "Admin Approver"
    # Decode JWT if provided and confirm the caller holds an admin/HR role
    if auth_h.startswith("Bearer "):
        token = auth_h.split(" ")[1]
        try:
            from jose import jwt
            from app.core.dependencies import SECRET_KEY, ALGORITHM
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            role = str(payload.get("role") or "").strip().lower()
            emp_c = payload.get("emp_code")
            # Look up full profile name and latest role from profile_master
            if emp_c:
                user_prof = db.query(Profile).filter(Profile.emp_code == emp_c).first()
                if user_prof:
                    role = (user_prof.role or role).strip().lower()
                    admin_name = f"{user_prof.first_name or ''} {user_prof.last_name or ''}".strip() or emp_c
            # Block non-admin callers when a role is explicitly present
            if role and role not in ["admin", "superadmin", "hr", "administrator"]:
                raise HTTPException(status_code=403, detail="Forbidden: Admin role required to perform this action.")
            if admin_name == "Admin Approver":
                admin_name = payload.get("sub") or "Admin Approver"
        except HTTPException:
            raise
        except Exception:
            pass
    return admin_name


# Approves a regularization request as an admin and syncs attendance records.
# Inputs: req_id (int), request (Request with optional comment/remarks), db (Session).
# Output: JSON dict with status, message, and updated request data.
@router.put("/{req_id}/approve")
@router.post("/{req_id}/approve")
async def approve_regularization_endpoint(
    req_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Level 2 Final Review (Admin):
    Approves request (admin_status=APPROVED, overall_status=APPROVED)
    and synchronizes attendance + recalculates hours.
    """
    comment = "Approved by Admin"
    # Read optional approval comment/remarks from request JSON body
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or comment
    except Exception:
        pass

    admin_name = _resolve_admin_user(request, db)

    # Apply approval through regularization_service and handle not-found/validation errors
    try:
        result = regularization_service.admin_action_request(
            db, req_id, "Approved", comment=comment, admin_name=admin_name
        )
        if not result:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {
            "status": "success",
            "message": "Regularization request approved and attendance synchronized.",
            "data": result,
            **result
        }
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Rejects a regularization request as an admin with a mandatory rejection reason.
# Inputs: req_id (int), request (Request with JSON reason/comment), db (Session).
# Output: JSON dict with status, message, and updated request data.
@router.put("/{req_id}/reject")
@router.post("/{req_id}/reject")
async def reject_regularization_endpoint(
    req_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Admin Rejection:
    Rejects regularization (admin_status=REJECTED, overall_status=REJECTED)
    with required reason. Does not update attendance.
    """
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass

    # Require a non-empty rejection reason from any supported payload key
    rejection_reason = str(body.get("rejection_reason") or body.get("reason") or body.get("comment") or body.get("remarks") or "").strip()
    if not rejection_reason:
        raise HTTPException(status_code=400, detail="Reason for rejection is required.")

    admin_name = _resolve_admin_user(request, db)

    # Record rejection in regularization_service without altering attendance logs
    try:
        result = regularization_service.admin_action_request(
            db, req_id, "Rejected", comment=rejection_reason, admin_name=admin_name
        )
        if not result:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {
            "status": "success",
            "message": "Request rejected successfully.",
            "data": result,
            **result
        }
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Directly updates the status and optional comment of a regularization request.
# Inputs: req_id (int), request (Request with JSON status/comment), db (Session).
# Output: JSON dict with status and updated request data, or HTTP 400/404.
@router.put("/{req_id}/status")
async def change_request_status(req_id: int, request: Request, db: Session = Depends(get_db)):
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    new_status = body.get("status") or "Approved"
    comment = body.get("comment") or body.get("remarks") or body.get("reason") or ""
    # Delegate status transition to regularization_service
    try:
        result = regularization_service.update_request_status(db, req_id, new_status, comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Request not found.")
        return {"status": "success", "data": result, **result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


# Deletes a regularization request from the primary table and any legacy/dynamic regularization tables.
# Inputs: req_id (int), current_user (Profile), db (Session). Output: JSON dict confirming deletion, or HTTP 400/403/404/500.
@router.delete("/{req_id}")
def delete_regularization_request(
    req_id: int,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req, _ = regularization_service.find_regularization_globally(db, req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Regularization request not found.")

    user_role = str(getattr(current_user, "role", "") or "").strip().lower()
    is_admin = "admin" in user_role
    req_emp = str(req.get("emp_code") or req.get("employee_id") or "").strip().lower()
    caller_identifiers = {
        str(val).strip().lower()
        for val in (getattr(current_user, "emp_code", None), getattr(current_user, "email", None))
        if val
    }
    if not is_admin and req_emp not in caller_identifiers:
        raise HTTPException(
            status_code=403,
            detail="You can only delete your own regularization requests."
        )

    overall = str(req.get("overall_status") or req.get("status") or "").strip().upper()
    mgr_status = str(req.get("manager_status") or "").strip().upper()
    is_pending = overall in ("", "PENDING", "PENDING_MANAGER") and mgr_status in ("", "PENDING")
    if not is_admin and not is_pending:
        raise HTTPException(
            status_code=400,
            detail="Only pending regularization requests can be deleted."
        )

    try:
        # Remove from primary regularizations table and clean up across discovered regularization tables
        db.execute(text("DELETE FROM regularizations WHERE id = :id"), {"id": req_id})
        for t in regularization_service.get_all_reg_tables(db):
            db.execute(text(f"DELETE FROM {t} WHERE id = :id"), {"id": req_id})
        db.commit()
        return {"status": "success", "message": "Deleted successfully", "id": req_id}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
