# ==============================================================================
# QUICKCHEX HRMS BACKEND - TICKETS_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/tickets_api.py
# Purpose: FastAPI route controller handling 'tickets_api' HTTP endpoints, authorization, and data processing.
# API Routes / Endpoints:
#   • router.post('', response_model=TicketResponse) -> create_ticket()
#   • router.get('/my', response_model=list[TicketResponse]) -> get_my_tickets()
#   • router.get('/all', response_model=list[TicketResponse]) -> get_all_tickets()
#   • router.put('/{ticket_id}/status', response_model=TicketResponse) -> update_ticket_status()
# ==============================================================================

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

# Import * from app.models.ticket_model for module operations
from app.models.ticket_model import * 
from app.models.profile_model import Profile
# Import UPLOAD_ROOT from app.core.storage for module operations
from app.core.storage import UPLOAD_ROOT
# Import get_db from app.db.session for module operations
from app.db.session import get_db
# Import get_current_user, require_roles from app.core.dependencies for module operations
from app.core.dependencies import get_current_user, require_roles
# Import calculate_priority from app.services.tickets_service for module operations
from app.services.tickets_service import calculate_priority
# Import APIRouter, Depends, File, HTTPException, UploadFile, status from fastapi for module operations
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
# Import Session from sqlalchemy.orm for module operations
from sqlalchemy.orm import Session

# ONE SINGLE ROUTER INSTANCE
router = APIRouter(prefix="/tickets", tags=["Tickets"])

TICKET_UPLOAD_DIR = (UPLOAD_ROOT / "tickets").resolve()
ALLOWED_ATTACHMENT_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024


def _is_ticket_admin(current_user) -> bool:
    user_role = (getattr(current_user, "role", "") or "").lower().replace(" ", "").replace("_", "")
    return user_role in {"admin", "superadmin", "hr", "manager"}


def _get_profiles_map(db: Session, emp_codes: set) -> dict[str, str]:
    if not emp_codes:
        return {}
    try:
        rows = db.query(Profile.emp_code, Profile.first_name, Profile.last_name).filter(Profile.emp_code.in_(emp_codes)).all()
        return {
            r.emp_code: f"{r.first_name or ''} {r.last_name or ''}".strip()
            for r in rows
            if f"{r.first_name or ''} {r.last_name or ''}".strip()
        }
    except Exception:
        return {}

def _format_ticket_response(ticket: Ticket, profiles_map: dict[str, str]) -> TicketResponse:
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

# 1. EMPLOYEE: Create a new ticket
@router.post("", response_model=TicketResponse)
def create_ticket(
    ticket: TicketCreate, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    calculated_priority = calculate_priority(ticket.impact, ticket.urgency)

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

# 2. EMPLOYEE: View their own tickets
@router.get("/my", response_model=list[TicketResponse])
def get_my_tickets(
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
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

# 3. ADMIN & EMPLOYEE: View tickets (Admin sees all, Employee sees their own)
@router.get("/all", response_model=list[TicketResponse])
def get_all_tickets(
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    try:
        user_role_is_admin = _is_ticket_admin(current_user)
        emp_code = getattr(current_user, "emp_code", "")

        if user_role_is_admin:
            # Admin sees all tickets across the company
            tickets = db.query(Ticket).order_by(Ticket.created_at.desc()).all()
        else:
            # Employee only sees tickets created by their emp_code
            tickets = db.query(Ticket).filter(Ticket.created_by == emp_code).order_by(Ticket.created_at.desc()).all()
        
        emp_codes = {t.created_by for t in tickets if t.created_by}
        profiles_map = _get_profiles_map(db, emp_codes)
        return [_format_ticket_response(t, profiles_map) for t in tickets]
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch tickets."
        )

# 3b. ATTACHMENT UPLOAD & AUTHORIZED VIEW/DOWNLOAD
@router.post("/{ticket_id}/attachment", response_model=TicketResponse)
async def upload_ticket_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    emp_code = getattr(current_user, "emp_code", "")
    if not _is_ticket_admin(current_user) and ticket.created_by != emp_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to attach files to this ticket")

    orig_name = Path(file.filename or "attachment").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_ATTACHMENT_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed formats: PNG, JPG, JPEG, WEBP, PDF.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded attachment is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Attachment exceeds 5 MB limit.")

    TICKET_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"ticket_{ticket_id}_{uuid4().hex[:8]}{ext}"
    stored_path = (TICKET_UPLOAD_DIR / stored_name).resolve()
    stored_path.write_bytes(content)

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


@router.get("/{ticket_id}/attachment")
def get_ticket_attachment(
    ticket_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    emp_code = getattr(current_user, "emp_code", "")
    if not _is_ticket_admin(current_user) and ticket.created_by != emp_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this attachment")

    if not getattr(ticket, "attachment_path", None):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No attachment found for this ticket")

    file_path = (TICKET_UPLOAD_DIR / Path(ticket.attachment_path).name).resolve()
    if not file_path.is_relative_to(TICKET_UPLOAD_DIR) or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file missing on server")

    return FileResponse(
        path=str(file_path),
        filename=ticket.attachment_name or file_path.name,
        content_disposition_type="inline",
    )


# 4. ADMIN & EMPLOYEE: Update ticket status
@router.put("/{ticket_id}/status", response_model=TicketResponse)
def update_ticket_status(
    ticket_id: int, 
    status_update: TicketUpdateStatus, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user) 
):
    try:
        ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
        if not ticket:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="Ticket not found"
            )

        is_admin = _is_ticket_admin(current_user)
        emp_code = getattr(current_user, "emp_code", "")

        # If not admin, only allow user to update their own ticket (e.g. cancel/close)
        if not is_admin and ticket.created_by != emp_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to update this ticket"
            )

        new_status = (status_update.status or "").strip()
        if not new_status:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status is required.")

        reason_text = (status_update.reason or status_update.close_reason or "").strip()
        if new_status.lower() == "closed" and not reason_text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please provide a reason before closing this ticket."
            )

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
