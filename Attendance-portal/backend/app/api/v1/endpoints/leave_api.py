# ==============================================================================
# QUICKCHEX HRMS BACKEND - LEAVE_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/leave_api.py
# Purpose: FastAPI route controller for employee leave applications, team/admin
#          leave views, leave balance statistics, and manager/admin approvals.
# Connects to:
#   - app.db.session (get_db) for database sessions
#   - app.services.leave_service for leave creation, balance debit, team/admin queries
#   - app.api.v1.endpoints.attendance_api (_resolve_emp_code) for user identification
#   - app.core.dependencies (SECRET_KEY, ALGORITHM) for decoding approver JWT tokens
#   - LeaveRequest & attendance tables (indirectly via leave_service)
# API Routes / Endpoints:
#   - POST /apply -> apply_for_leave()
#   - GET /history/{emp_code} -> get_leave_history()
#   - GET /team/{tl_emp_code} -> get_team_leave_requests()
#   - PUT/POST /{leave_id}/approve -> approve_leave()
#   - PUT/POST /{leave_id}/reject -> reject_leave()
#   - GET /stats/{emp_code} -> get_user_leave_stats()
#   - GET /admin/all -> get_all_leaves_admin_endpoint()
# ==============================================================================

# FastAPI routing/request primitives, SQLAlchemy Session, DB dependency, and leave service
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services import leave_service
from typing import List, Optional

# Router instance for leave endpoints (mounted under leave prefix by main router)
router = APIRouter(tags=["Leaves"])


# ==============================================================================
# ASK FOR LEAVE: Employee submits a new leave request
# ==============================================================================
# Purpose: Submits a leave application on behalf of the authenticated employee.
# Inputs: request (FastAPI Request containing JSON leave payload and auth header), db (DB session).
# Output: Dict with status, message, and created leave record details.
@router.post("/apply")
async def apply_for_leave(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    How asking for leave works step by step:
    1. Finds out which employee is asking for leave.
    2. Reads the dates, reason, and type of leave (Casual, Sick, etc.).
    3. Saves the request into the database so their boss can see it.
    4. Marks the status as 'Pending Manager Approval'.
    """
    # Parse request body safely, then resolve employee code and create leave request
    try:
        from app.api.v1.endpoints.attendance_api import _resolve_emp_code
        try:
            data = await request.json()
        except Exception:
            data = {}
            
        # Resolve employee from JWT/headers, falling back to emp_code in payload
        emp_code = _resolve_emp_code(request, db, data) or data.get("emp_code")
        if not emp_code:
            raise HTTPException(status_code=401, detail="Please log in first to apply for leave.")
            
        # Persist the leave request via leave_service and return combined payload
        res = leave_service.create_leave_request(db, data, emp_code)
        return {
            "status": "success",
            "message": "Leave application submitted successfully. Awaiting manager approval.",
            "data": res,
            **res
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# PAST LEAVES: See all past leaves for this employee
# ==============================================================================
# Purpose: Retrieves all historical and pending leave requests for a given employee.
# Inputs: emp_code (str), db (DB session).
# Output: List of leave request records for the employee.
@router.get("/history/{emp_code}")
def get_leave_history(
    emp_code: str,
    db: Session = Depends(get_db)
):
    """
    Shows a list of all leaves this employee asked for in the past,
    and whether each leave was Approved, Rejected, or is still Pending.
    """
    return leave_service.get_leave_requests(db, emp_code)


# ==============================================================================
# TEAM LEAVES: Boss sees leave requests from their team
# ==============================================================================
# Purpose: Lists leave requests submitted by employees reporting to a team lead.
# Inputs: tl_emp_code (str, team lead's emp_code), db (DB session).
# Output: List of team leave request records for manager review.
@router.get("/team/{tl_emp_code}")
def get_team_leave_requests(
    tl_emp_code: str, 
    db: Session = Depends(get_db)
):
    """
    Shows the manager all the leave requests sent by their team members,
    so the manager can review and approve or reject them.
    """
    return leave_service.get_team_leaves(db, tl_emp_code)


# ==============================================================================
# APPROVE LEAVE: Boss or Admin approves the leave
# ==============================================================================
# Purpose: Approves a leave request, deducts leave balance, and updates attendance records.
# Inputs: leave_id (int), request (Request with optional comment/remarks and Bearer JWT), db (DB session).
# Output: Dict with status, confirmation message, and updated leave record.
@router.put("/{leave_id}/approve")
@router.post("/{leave_id}/approve")
async def approve_leave(
    leave_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Approves the leave:
    1. Marks the leave as 'Approved'.
    2. Takes the approved days out of the employee's remaining leave balance.
    3. Updates the attendance table so those days are marked as 'Leave'.
    """
    # Extract optional approval comment/remarks if JSON body is provided
    comment = ""
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or ""
    except Exception:
        pass

    # Decode approver identity from Authorization Bearer JWT if present
    admin_name = "Admin Approver"
    auth_h = request.headers.get("authorization", "")
    if auth_h.startswith("Bearer "):
        try:
            from jose import jwt
            from app.core.dependencies import SECRET_KEY, ALGORITHM
            payload = jwt.decode(auth_h.split(" ")[1], SECRET_KEY, algorithms=[ALGORITHM])
            admin_name = payload.get("sub") or admin_name
        except Exception:
            pass

    # Apply approval atomically in leave_service and map domain/not-found errors to HTTP codes
    try:
        result = leave_service.admin_action_leave(db, leave_id, "Approved", admin_name=admin_name, comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {"status": "success", "message": "Leave application approved successfully.", "data": result, **result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# REJECT LEAVE: Boss or Admin rejects the leave
# ==============================================================================
# Purpose: Rejects a leave request without deducting days from the employee's balance.
# Inputs: leave_id (int), request (Request with optional reason/comment and Bearer JWT), db (DB session).
# Output: Dict with status, confirmation message, and updated leave record.
@router.put("/{leave_id}/reject")
@router.post("/{leave_id}/reject")
async def reject_leave(
    leave_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Rejects the leave:
    1. Marks the leave as 'Rejected'.
    2. Saves the reason why the leave was rejected so the employee can read it.
    3. Does NOT deduct any days from the employee's leave balance.
    """
    # Extract optional rejection reason or remarks from request body
    comment = ""
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("reason") or body.get("remarks") or ""
    except Exception:
        pass

    # Decode reviewer identity from Authorization Bearer JWT if present
    admin_name = "Admin Approver"
    auth_h = request.headers.get("authorization", "")
    if auth_h.startswith("Bearer "):
        try:
            from jose import jwt
            from app.core.dependencies import SECRET_KEY, ALGORITHM
            payload = jwt.decode(auth_h.split(" ")[1], SECRET_KEY, algorithms=[ALGORITHM])
            admin_name = payload.get("sub") or admin_name
        except Exception:
            pass

    # Record rejection in leave_service and handle missing or invalid requests
    try:
        result = leave_service.admin_action_leave(db, leave_id, "Rejected", admin_name=admin_name, comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {"status": "success", "message": "Request rejected successfully.", "data": result, **result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# ENDPOINT: Employee Leave Statistics & Quotas
# ==============================================================================
# Purpose: Returns leave quotas, used days, and pending counts for an employee.
# Inputs: emp_code (str), db (DB session).
# Output: Leave stats summary object from leave_service.
@router.get("/stats/{emp_code}")
def get_user_leave_stats(
    emp_code: str, 
    db: Session = Depends(get_db)
):
    """Returns available leave balances, used days, and pending request counts."""
    return leave_service.get_leave_stats(db, emp_code)


# ==============================================================================
# ENDPOINT: Master Company-Wide Leaves List (Admin View)
# ==============================================================================
# Purpose: Fetches all employee leave requests across the organization for HR/Admin review.
# Inputs: db (DB session).
# Output: List of all leave records from leave_service.
@router.get("/admin/all")
def get_all_leaves_admin_endpoint(db: Session = Depends(get_db)):
    """Fetches all employee leave applications across the organization for HR review."""
    return leave_service.get_all_leaves_admin(db)
