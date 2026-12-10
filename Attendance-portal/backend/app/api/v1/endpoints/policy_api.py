# ==============================================================================
# QUICKCHEX HRMS BACKEND - POLICY_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/policy_api.py
# Purpose: FastAPI route controller for viewing, downloading, uploading, updating,
#          deleting, and changing publication status of company HR policy documents.
# Connects to:
#   - Models: Policy, PolicyResponse (app.models.policy_model)
#   - Services: PolicyService (app.services.policy_service),
#               ensure_policy_file_exists (app.services.policy_generator),
#               NotificationService (app.services.notification_service)
#   - Core/DB: get_db (app.db.session), get_current_user (app.core.dependencies),
#              require_role (app.core.role_checker), UPLOAD_ROOT (app.core.storage)
#   - Database/Storage: policies table (via Policy ORM) and files in UPLOAD_ROOT/policies
# ==============================================================================

# Standard library and FastAPI/SQLAlchemy imports for file handling, routing, and DB access
from pathlib import Path
from uuid import uuid4
import re
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Request
from sqlalchemy.orm import Session
from app.models.policy_model import Policy, PolicyResponse
from app.services.policy_service import PolicyService
from app.db.session import get_db
from app.core.dependencies import get_current_user
from app.core.role_checker import require_role
from app.core.storage import UPLOAD_ROOT
from fastapi.responses import FileResponse
from app.services.policy_generator import ensure_policy_file_exists

# Router and upload constraints for policy documents (20 MB max, office/PDF formats)
router = APIRouter(prefix="/policies", tags=["Policies"])
MAX_POLICY_FILE_BYTES = 20 * 1024 * 1024
ALLOWED_POLICY_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx"}


# Purpose: Validate and save an uploaded policy document to disk with a unique sanitized filename.
# Inputs: file (UploadFile) - uploaded document from multipart form data.
# Outputs: tuple (stored_name, destination Path) of the saved file.
async def _store_policy_file(file: UploadFile):
    # Ensure a file with a valid filename was uploaded
    if not file or not file.filename:
        raise HTTPException(status_code=400, detail="No policy document file provided.")

    # Reject unsupported file extensions
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_POLICY_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed types: {', '.join(sorted(ALLOWED_POLICY_EXTENSIONS))}",
        )

    # Read file contents and enforce the 20 MB size limit
    content = await file.read()
    if len(content) > MAX_POLICY_FILE_BYTES:
        raise HTTPException(
            status_code=400,
            detail="File size exceeds the 20MB limit.",
        )

    # Create target directory if needed and build a collision-free filename
    policies_dir = UPLOAD_ROOT / "policies"
    policies_dir.mkdir(parents=True, exist_ok=True)

    clean_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", Path(file.filename).stem)[:40]
    stored_name = f"{clean_stem}_{uuid4().hex[:10]}{ext}"
    destination = policies_dir / stored_name

    # Write uploaded bytes to disk
    with open(destination, "wb") as f:
        f.write(content)

    return stored_name, destination


# Purpose: Best-effort removal of a policy document file from possible upload directories.
# Inputs: file_path (str) - stored relative path or filename of the policy document.
# Outputs: None.
def _remove_policy_file(file_path: str):
    if not file_path:
        return
    # Normalize slashes and check candidate storage locations under UPLOAD_ROOT
    cleaned = str(file_path).replace("\\", "/").strip().lstrip("/")
    possible_paths = [
        UPLOAD_ROOT / cleaned,
        UPLOAD_ROOT / "policies" / Path(cleaned).name,
        UPLOAD_ROOT / Path(cleaned).name,
    ]
    # Try deleting any matching file, ignoring filesystem errors
    for p in possible_paths:
        try:
            if p.is_file():
                p.unlink(missing_ok=True)
        except Exception:
            pass


# Route: List all policies for authenticated users and ensure each has a backing file
# Purpose: Fetch all policy records from the database.
# Inputs: db (Session), _user (authenticated user).
# Outputs: list of PolicyResponse objects.
@router.get("/", response_model=list[PolicyResponse])
def read_policies(
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    policies = PolicyService.get_all_policies(db)
    # Generate/verify fallback document files for policies without disrupting listing on error
    for p in policies:
        try:
            ensure_policy_file_exists(p)
        except Exception:
            pass
    return policies


# Route: Fetch a single policy by its ID
# Purpose: Retrieve details for one policy record.
# Inputs: policy_id (int), db (Session), _user (authenticated user).
# Outputs: PolicyResponse object or 404 if not found.
@router.get("/{policy_id}", response_model=PolicyResponse)
def get_policy_by_id(
    policy_id: int,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    # Ensure the backing file exists on disk if possible
    try:
        ensure_policy_file_exists(policy)
    except Exception:
        pass
    return policy


# Route: Download the document file attached to a policy
# Purpose: Stream the policy file as an HTTP attachment.
# Inputs: policy_id (int), db (Session), _user (authenticated user).
# Outputs: FileResponse for the policy document or 404 if missing.
@router.get("/{policy_id}/file")
def get_policy_file(
    policy_id: int,
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Locate or generate the policy file and stream it with an appropriate MIME type
    try:
        candidate = ensure_policy_file_exists(policy)
        if candidate and candidate.is_file():
            filename = f"{policy.name or 'policy'}{candidate.suffix}"
            return FileResponse(
                path=str(candidate),
                filename=filename,
                media_type="application/pdf" if candidate.suffix.lower() == ".pdf" else "application/octet-stream",
            )
    except Exception:
        pass

    raise HTTPException(status_code=404, detail="Policy document file not found on disk")


# Route: Create a new policy with an uploaded document (admin/superadmin/manager only)
# Purpose: Store the uploaded file, create the DB record, and notify users if published.
# Inputs: form metadata fields, file (UploadFile), db (Session), _admin (authorized role).
# Outputs: newly created Policy record.
@router.post("/", status_code=201)
async def add_policy(
    name: str = Form(...),
    department: str = Form(...),
    description: str = Form(...),
    file: UploadFile = File(...),
    category: str = Form("General"),
    publish_date: str = Form(""),
    updated_date: str = Form(""),
    version_number: str = Form("1.0"),
    status_value: str = Form("Draft", alias="status"),
    db: Session = Depends(get_db),
    _admin=Depends(require_role(["admin", "superadmin", "manager"])),
):
    # Save the uploaded file first so we can clean it up if DB creation fails
    stored_name, destination = await _store_policy_file(file)
    try:
        created_policy = PolicyService.create_policy(
            db,
            name,
            department,
            description,
            stored_name,
            category=category,
            publish_date=publish_date,
            updated_date=updated_date,
            version_number=version_number,
            status=status_value,
        )
        # Send notifications to employees/managers if the policy is created as Published
        if str(status_value).strip().lower() == "published":
            try:
                from app.services.notification_service import NotificationService
                NotificationService.create_policy_update_notifications(
                    db=db,
                    policy=created_policy,
                )
            except Exception as notif_err:
                import logging
                logging.getLogger("uvicorn.error").warning(f"Policy create notification warning: {notif_err}")
        return created_policy
    except Exception:
        # Remove the uploaded file and roll back the DB transaction on any failure
        destination.unlink(missing_ok=True)
        db.rollback()
        raise


# Route: Delete a policy and its stored file (admin/superadmin/manager only)
# Purpose: Remove the policy row from the database and delete its disk file.
# Inputs: policy_id (int), db (Session), _admin (authorized role).
# Outputs: JSON confirmation message.
@router.delete("/{policy_id}")
async def delete_policy(
    policy_id: int,
    db: Session = Depends(get_db),
    _admin=Depends(require_role(["admin", "superadmin", "manager"])),
):
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    old_file_path = policy.file_path
    db.delete(policy)
    db.commit()
    # Delete the old file only after the database deletion commits
    _remove_policy_file(old_file_path)
    return {"message": "Policy deleted successfully"}


# Route: Update an existing policy's metadata and/or document file (admin/superadmin/manager only)
# Purpose: Apply partial form updates, optionally replace the file, and notify users of updates.
# Inputs: policy_id (int), optional form fields and file, db (Session), _admin (authorized role).
# Outputs: updated PolicyResponse object.
@router.put("/{policy_id}", response_model=PolicyResponse)
async def update_policy(
    policy_id: int,
    name: str = Form(None),
    title: str = Form(None),
    department: str = Form(None),
    description: str = Form(None),
    category: str = Form(None),
    publish_date: str = Form(None),
    updated_date: str = Form(None),
    version_number: str = Form(None),
    status_value: str = Form(None, alias="status"),
    file: UploadFile = File(None),
    db: Session = Depends(get_db),
    _admin=Depends(require_role(["admin", "superadmin", "manager"])),
):
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Track previous version for notification context and apply non-null form fields
    old_version = policy.version_number
    for key, value in {
        "name": name or title,
        "department": department,
        "description": description,
        "category": category,
        "publish_date": publish_date,
        "updated_date": updated_date,
        "version_number": version_number,
        "status": status_value,
    }.items():
        if value is not None:
            setattr(policy, key, value)

    # Store replacement document file if a new file was uploaded
    old_file_path = policy.file_path
    new_file_path = None
    if file and file.filename:
        stored_name, destination = await _store_policy_file(file)
        new_file_path = stored_name
        policy.file_path = f"uploads/policies/{stored_name}"

    # Commit DB changes; clean up newly uploaded file if commit fails
    try:
        db.commit()
        db.refresh(policy)
    except Exception:
        db.rollback()
        if new_file_path:
            _remove_policy_file(new_file_path)
        raise
    # Delete the superseded file after commit succeeds
    if new_file_path:
        _remove_policy_file(old_file_path)

    # Automatically create notifications for active managers and employees
    try:
        from app.services.notification_service import NotificationService
        NotificationService.create_policy_update_notifications(
            db=db,
            policy=policy,
            old_version=old_version,
        )
    except Exception as notif_err:
        import logging
        logging.getLogger("uvicorn.error").warning(f"Policy update notification warning: {notif_err}")

    return policy


# Route: Change a policy's publication status (admin/superadmin/manager only)
# Purpose: Toggle or set status to Draft, Published, or Archived and notify when newly published.
# Inputs: policy_id (int), request (Request JSON with 'status' or 'published'), db (Session), _admin.
# Outputs: updated PolicyResponse object.
@router.patch("/{policy_id}", response_model=PolicyResponse)
async def update_policy_status(
    policy_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _admin=Depends(require_role(["admin", "superadmin", "manager"])),
):
    policy = db.query(Policy).filter(Policy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    # Extract status from JSON payload, supporting boolean 'published' fallback
    body = await request.json()
    status_value = body.get("status")
    if status_value is None and "published" in body:
        status_value = "Published" if body["published"] else "Draft"
    if status_value not in {"Draft", "Published", "Archived"}:
        raise HTTPException(status_code=400, detail="Status must be Draft, Published, or Archived.")

    old_status = policy.status
    policy.status = status_value
    db.commit()
    db.refresh(policy)

    # Notify employees only when transitioning into Published status
    if status_value == "Published" and old_status != "Published":
        try:
            from app.services.notification_service import NotificationService
            NotificationService.create_policy_update_notifications(
                db=db,
                policy=policy,
            )
        except Exception as notif_err:
            import logging
            logging.getLogger("uvicorn.error").warning(f"Policy publish notification warning: {notif_err}")

    return policy
