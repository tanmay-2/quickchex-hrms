# ==============================================================================
# QUICKCHEX HRMS BACKEND - TICKETS_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/tickets_api.py
# Purpose: FastAPI route controller for employee support/helpdesk tickets,
#          including ticket creation, role-based listing, attachment uploads,
#          and status/closure updates.
# Connects to:
#   - app.models.ticket_model (Ticket ORM model, TicketCreate, TicketUpdateStatus,
#     TicketResponse schemas) -> tickets database table
#   - app.models.profile_model (Profile) -> profile_master table for employee names
#   - app.core.storage (UPLOAD_ROOT) for storing uploaded ticket attachments on disk
#   - app.db.session (get_db) for database sessions
#   - app.core.dependencies (get_current_user, require_roles) for authentication
#   - app.services.tickets_service (calculate_priority) for impact/urgency matrix
# API Routes / Endpoints:
#   - POST /tickets -> create_ticket()
#   - GET /tickets/my -> get_my_tickets()
#   - GET /tickets/all -> get_all_tickets()
#   - POST /tickets/{ticket_id}/attachment -> upload_ticket_attachment()
#   - GET /tickets/{ticket_id}/attachment -> get_ticket_attachment()
#   - PUT /tickets/{ticket_id}/status -> update_ticket_status()
# ==============================================================================

# Standard library utilities for UTC timestamps, file paths, and unique filenames
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

# Ticket ORM/Pydantic models, employee profile model, storage root, DB, auth, and priority service
from app.models.ticket_model import * 
from app.models.profile_model import Profile
from app.core.storage import UPLOAD_ROOT
from app.db.session import get_db
from app.core.dependencies import get_current_user, require_roles
from app.services.tickets_service import calculate_priority
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

# Router for all helpdesk ticket endpoints under /tickets
router = APIRouter(prefix="/tickets", tags=["Tickets"])

# Directory and validation constraints for uploaded ticket attachments (5 MB max)
TICKET_UPLOAD_DIR = (UPLOAD_ROOT / "tickets").resolve()
ALLOWED_ATTACHMENT_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024


# Purpose: Checks whether the authenticated user has admin/HR/manager privileges on tickets.
# Inputs: current_user (Profile/user object with a role attribute).
# Output: True if user can view/manage all tickets, False otherwise.
def _is_ticket_admin(current_user) -> bool:
    # Normalize role string by stripping spaces and underscores for reliable matching
    user_role = (getattr(current_user, "role", "") or "").lower().replace(" ", "").replace("_", "")
    return user_role in {"admin", "superadmin", "hr", "manager"}


# Purpose: Batch-fetches employee full names from Profile for a set of employee codes.
# Inputs: db (DB session), emp_codes (set of emp_code strings).
# Output: Dict mapping emp_code -> "First Last" name; empty dict on empty input or error.
def _get_profiles_map(db: Session, emp_codes: set) -> dict[str, str]:
    if not emp_codes:
        return {}
    # Query only needed columns to avoid N+1 profile lookups when formatting ticket lists
    try:
        rows = db.query(Profile.emp_code, Profile.first_name, Profile.last_name).filter(Profile.emp_code.in_(emp_codes)).all()
        return {
            r.emp_code: f"{r.first_name or ''} {r.last_name or ''}".strip()
            for r in rows
            if f"{r.first_name or ''} {r.last_name or ''}".strip()
        }
    except Exception:
        return {}

# Purpose: Converts a Ticket ORM row into the TicketResponse API schema with resolved creator name and attachment URL.
# Inputs: ticket (Ticket ORM instance), profiles_map (dict of emp_code -> employee full name).
# Output: TicketResponse Pydantic model.
def _format_ticket_response(ticket: Ticket, profiles_map: dict[str, str]) -> TicketResponse:
    # Fall back to emp_code or generic label if profile name is missing
    emp_name = profiles_map.get(ticket.created_by) or ticket.created_by or "Employee"
    has_attachment = bool(getattr(ticket, "attachment_path", None))
    return TicketResponse(
        id=ticket.id,
        title=ticket.title,
        description=ticket.description or "",
        category=getattr(ticket, "category", None) or "General Query",
        status=ticket.status,
        created_by=ticket.created_by,
        employee_name=emp_name,
        created_at=ticket.created_at,
        impact=ticket.impact,
        urgency=ticket.urgency,
        priority=ticket.priority,
        attachment_name=getattr(ticket, "attachment_name", None),
        attachment_url=f"/api/v1/tickets/{ticket.id}/attachment" if has_attachment else None,
        close_reason=getattr(ticket, "close_reason", None),
        closed_by=getattr(ticket, "closed_by", None),
        closed_at=getattr(ticket, "closed_at", None),
    )

# --- ENDPOINTS ---

# Purpose: Creates a new helpdesk ticket for the logged-in employee with auto-calculated priority.
# Inputs: ticket (TicketCreate payload), db (DB session), current_user (authenticated user).
# Output: TicketResponse for the newly created ticket.
@router.post("", response_model=TicketResponse)
def create_ticket(
    ticket: TicketCreate, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    # Compute priority from impact and urgency via tickets_service
    calculated_priority = calculate_priority(ticket.impact, ticket.urgency)

    # Build the new Ticket ORM record with initial status "Open"
    new_ticket = Ticket(
        title=ticket.title,
        description=ticket.description,
        category=(ticket.category or "General Query").strip() or "General Query",
        created_by=current_user.emp_code, 
        status="Open",
        impact=ticket.impact,
        urgency=ticket.urgency,
        priority=calculated_priority
    )
    
    # Persist the ticket to the database and return formatted response
    try:
        db.add(new_ticket)
        db.commit()
        db.refresh(new_ticket)
        profiles_map = _get_profiles_map(db, {new_ticket.created_by})
        return _format_ticket_response(new_ticket, profiles_map)
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create ticket."
        )

# Purpose: Lists all tickets created by the currently authenticated employee, newest first.
# Inputs: db (DB session), current_user (authenticated user).
# Output: List of TicketResponse objects belonging to current_user.
@router.get("/my", response_model=list[TicketResponse])
def get_my_tickets(
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    # Fetch tickets filtered by current user's emp_code and enrich with creator names
    try:
        tickets = db.query(Ticket).filter(Ticket.created_by == current_user.emp_code).order_by(Ticket.created_at.desc()).all()
        emp_codes = {t.created_by for t in tickets if t.created_by}
        profiles_map = _get_profiles_map(db, emp_codes)
        return [_format_ticket_response(t, profiles_map) for t in tickets]
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch tickets."
        )

# Purpose: Lists tickets based on user role (all company tickets for admins/HR/managers, own tickets otherwise).
# Inputs: db (DB session), current_user (authenticated user).
# Output: List of TicketResponse objects sorted newest first.
@router.get("/all", response_model=list[TicketResponse])
def get_all_tickets(
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    try:
        user_role_is_admin = _is_ticket_admin(current_user)
        emp_code = getattr(current_user, "emp_code", "")

        if user_role_is_admin:
            # Admin/HR/Manager sees all tickets across the company
            tickets = db.query(Ticket).order_by(Ticket.created_at.desc()).all()
        else:
            # Standard employee only sees tickets created by their emp_code
            tickets = db.query(Ticket).filter(Ticket.created_by == emp_code).order_by(Ticket.created_at.desc()).all()
        
        # Batch-resolve employee names to format all ticket responses efficiently
        emp_codes = {t.created_by for t in tickets if t.created_by}
        profiles_map = _get_profiles_map(db, emp_codes)
        return [_format_ticket_response(t, profiles_map) for t in tickets]
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch tickets."
        )

# Purpose: Validates and stores an image or PDF attachment for a ticket on disk and updates the DB record.
# Inputs: ticket_id (int), file (UploadFile), db (DB session), current_user (authenticated user).
# Output: Updated TicketResponse including the new attachment metadata and URL.
@router.post("/{ticket_id}/attachment", response_model=TicketResponse)
async def upload_ticket_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    # Verify the target ticket exists
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    # Only admins or the ticket creator may attach files
    emp_code = getattr(current_user, "emp_code", "")
    if not _is_ticket_admin(current_user) and ticket.created_by != emp_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to attach files to this ticket")

    # Sanitize original filename and validate extension
    orig_name = Path(file.filename or "attachment").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_ATTACHMENT_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed formats: PNG, JPG, JPEG, WEBP, PDF.",
        )

    # Read file bytes and enforce non-empty and max 5 MB size limits
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded attachment is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Attachment exceeds 5 MB limit.")

    # Write file using a collision-safe filename inside TICKET_UPLOAD_DIR
    TICKET_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"ticket_{ticket_id}_{uuid4().hex[:8]}{ext}"
    stored_path = (TICKET_UPLOAD_DIR / stored_name).resolve()
    stored_path.write_bytes(content)

    # Update ticket DB columns; remove the written file if DB commit fails to avoid orphans
    try:
        ticket.attachment_name = orig_name
        ticket.attachment_path = stored_name
        db.commit()
        db.refresh(ticket)
        profiles_map = _get_profiles_map(db, {ticket.created_by})
        return _format_ticket_response(ticket, profiles_map)
    except Exception:
        db.rollback()
        if stored_path.exists():
            stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to save attachment.")


# Purpose: Serves a ticket's uploaded attachment inline to authorized users (admin or ticket owner).
# Inputs: ticket_id (int), db (DB session), current_user (authenticated user).
# Output: FileResponse streaming the attachment file inline.
@router.get("/{ticket_id}/attachment")
def get_ticket_attachment(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    # Ensure ticket exists and user is authorized to view its attachment
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    emp_code = getattr(current_user, "emp_code", "")
    if not _is_ticket_admin(current_user) and ticket.created_by != emp_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this attachment")

    if not getattr(ticket, "attachment_path", None):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No attachment found for this ticket")

    # Resolve path safely inside TICKET_UPLOAD_DIR to prevent directory traversal
    file_path = (TICKET_UPLOAD_DIR / Path(ticket.attachment_path).name).resolve()
    if not file_path.is_relative_to(TICKET_UPLOAD_DIR) or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file missing on server")

    return FileResponse(
        path=str(file_path),
        filename=ticket.attachment_name or file_path.name,
        content_disposition_type="inline",
    )


# Purpose: Updates a ticket's status and records closure reason/timestamp when closing a ticket.
# Inputs: ticket_id (int), status_update (TicketUpdateStatus payload), db (DB session), current_user (authenticated user).
# Output: Updated TicketResponse.
@router.put("/{ticket_id}/status", response_model=TicketResponse)
def update_ticket_status(
    ticket_id: int, 
    status_update: TicketUpdateStatus, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user) 
):
    try:
        # Look up ticket by ID
        ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
        if not ticket:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="Ticket not found"
            )

        is_admin = _is_ticket_admin(current_user)
        emp_code = getattr(current_user, "emp_code", "")

        # Non-admins may only update tickets they created themselves
        if not is_admin and ticket.created_by != emp_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to update this ticket"
            )

        # Validate non-empty status and require a closure reason when closing
        new_status = (status_update.status or "").strip()
        if not new_status:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status is required.")

        reason_text = (status_update.reason or status_update.close_reason or "").strip()
        if new_status.lower() == "closed" and not reason_text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please provide a reason before closing this ticket."
            )

        # Apply status change and audit fields if ticket is being closed
        ticket.status = new_status
        if reason_text:
            ticket.close_reason = reason_text
        if new_status.lower() == "closed":
            ticket.closed_by = emp_code
            ticket.closed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(ticket)
        profiles_map = _get_profiles_map(db, {ticket.created_by})
        return _format_ticket_response(ticket, profiles_map)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update ticket status."
        )
