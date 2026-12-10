# ==============================================================================
# QUICKCHEX HRMS BACKEND - PROFILE_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/profile_api.py
# Purpose: FastAPI route controller for employee profiles, avatars, team lists,
#          and workforce statistics.
# Connects to: app.db.session (get_db), app.core.dependencies (get_current_user,
#              require_roles), app.core.storage (UPLOAD_ROOT),
#              app.services.profile_service (get_profile, update_profile, delete_profile),
#              app.schemas.profile_schema (ProfileUpdateSchema, TeamMemberResponse),
#              and app.models.profile_model (Profile / profile_master table).
# API Routes / Endpoints:
#   • router.post('/upload-image/{emp_code}') -> upload_profile_picture()
#   • router.get('/employees') -> get_all_employees_no_slash()
#   • router.get('/employees/') -> get_all_employees()
#   • router.get('/me') -> get_my_profile_endpoint()
#   • router.get('/team/me', response_model=List[TeamMemberResponse]) -> get_my_team()
#   • router.get('/me/avatar') -> get_my_avatar()
#   • router.get('/team-leads/') -> get_team_leads()
#   • router.get('/employees/stats') -> get_employee_stats()
#   • router.get('/{emp_code}') -> get_profile_api()
#   • router.put('/{emp_code}') -> update_profile_api()
#   • router.delete('/{emp_code}') -> delete_profile_api()
# ==============================================================================

# Standard library, FastAPI, SQLAlchemy, and typing imports
import os
import shutil
import time
import datetime
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Form, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional

# Internal database, auth, storage, service, schema, and ORM model imports
from app.db.session import get_db
from app.core.dependencies import get_current_user, require_roles
from app.core.storage import UPLOAD_ROOT
from app.services.profile_service import get_profile, update_profile, delete_profile
from app.schemas.profile_schema import ProfileUpdateSchema, TeamMemberResponse
from app.models.profile_model import Profile

# Router mounted under /profile for all profile-related endpoints
router = APIRouter(prefix="/profile", tags=["Profile"])

# Directory on disk where uploaded employee profile pictures are stored
UPLOAD_DIR = UPLOAD_ROOT / "profiles"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


# Checks whether the current user is allowed to view or access a target employee's profile.
# Inputs: current_user (Profile), target (Profile). Output: bool (True if authorized).
def _can_access_profile(current_user: Profile, target: Profile) -> bool:
    role = (current_user.role or "").strip().lower()
    # Admins, superadmins, and administrators can access any profile
    if role in {"admin", "superadmin", "administrator"}:
        return True
    # Employees can always access their own profile
    if current_user.emp_code == target.emp_code:
        return True
    # Managers and team leaders can access profiles of their direct reports
    return role in {"manager", "teamleader", "team_leader"} and target.reporting_supervisor == current_user.emp_code

# ==========================================
# 1. SPECIFIC ROUTES (Must go first!)
# ==========================================

# Regex import used to sanitize uploaded employee code path parameters
import re

# Uploads and saves a profile image file for an employee and updates profile_master.
# Inputs: emp_code (str), file (UploadFile), db (Session), current_user (Profile).
# Output: JSON dict with status, message, and public image_url path.
@router.post("/upload-image/{emp_code}")
def upload_profile_picture(
    emp_code: str, 
    file: UploadFile = File(...), 
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user)
):
    # Strip unsafe characters from emp_code to prevent directory traversal
    clean_code = re.sub(r"[^a-zA-Z0-9_-]", "", emp_code)
    if not clean_code:
        raise HTTPException(status_code=400, detail="Invalid employee code")

    # Allow only HR/Admin roles or the employee themselves to update the avatar
    role = (current_user.role or "").strip().lower()
    if role not in ("admin", "superadmin", "hr", "administrator") and current_user.emp_code.lower() != clean_code.lower():
        raise HTTPException(status_code=403, detail="Forbidden: You cannot modify another employee's profile picture.")

    # Validate MIME type and file extension against supported image formats
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    extension = os.path.splitext(file.filename)[1].lower()
    if extension not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        raise HTTPException(status_code=400, detail="Unsupported image format. Use JPG, PNG, WEBP, or GIF.")

    # Build local disk path and normalized forward-slash DB path
    filename = f"profile_{clean_code}{extension}"
    file_path = os.path.join(UPLOAD_DIR, filename)
    db_path = file_path.replace("\\", "/")

    # Write uploaded image stream to disk
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not save file: {str(e)}")

    # Persist the relative image path in the profile_master table
    query = text("UPDATE profile_master SET profile_image = :path WHERE emp_code = :code")
    try:
        db.execute(query, {"path": db_path, "code": clean_code})
        db.commit()
        return {
            "status": "success", 
            "message": "Profile image uploaded successfully",
            "image_url": f"/{db_path}"
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Database update failed")

# Alias route without trailing slash that delegates to get_all_employees.
# Inputs: limit (optional int), offset (optional int), db (Session), _user (Profile). Output: list of employee dicts.
@router.get("/employees")
def get_all_employees_no_slash(
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db),
    _user: Profile = Depends(require_roles(["admin", "manager", "teamleader", "employee"])),
):
    return get_all_employees(limit=limit, offset=offset, db=db, _user=_user)

# Lists all employees ordered by employee code with optional pagination and normalized fields.
# Inputs: limit (optional int), offset (optional int), db (Session), _user (Profile).
# Output: List of formatted employee summary dicts.
@router.get("/employees/")
def get_all_employees(
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db),
    _user: Profile = Depends(require_roles(["admin", "manager", "teamleader", "employee"])),
):
    # Query profiles ordered by emp_code and apply optional pagination
    q = db.query(Profile).order_by(Profile.emp_code.asc())
    if limit is not None:
        q = q.offset(offset or 0).limit(limit)
    employees = q.all()
    res = []

    # Normalize name, email, image URL, and employment metadata for each employee
    for emp in employees:
        first = (emp.first_name or "").strip()
        last = (emp.last_name or "").strip()
        emp_email = (emp.email or "").strip()
        
        # Combine first and last names without duplicating identical values
        if first and last:
            if first.lower() == last.lower():
                raw_name = first
            else:
                raw_name = f"{first} {last}".strip()
        else:
            raw_name = first or last or ""

        # Discard placeholder names that are actually the employee's email address
        clean_name = raw_name if raw_name else None
        if clean_name and emp_email:
            if clean_name.lower() == emp_email.lower():
                clean_name = None
            elif clean_name.lower() == f"{emp_email.lower()} {emp_email.lower()}":
                clean_name = None

        # Fall back to emp_code if no clean display name was found
        if not clean_name:
            clean_name = emp.emp_code or "Employee"

        # Normalize stored profile image path to a leading-slash URL
        img_url = None
        if emp.profile_image:
            path = emp.profile_image.replace("\\", "/").lstrip("/")
            img_url = f"/{path}"

        # Append standardized employee payload supporting both legacy and frontend keys
        res.append({
            "id": emp.emp_code,
            "emp_code": emp.emp_code,
            "employee_id": emp.emp_code,
            "employeeId": emp.emp_code,
            "first_name": emp.first_name or "",
            "last_name": emp.last_name or "",
            "name": clean_name,
            "role": (emp.role or "employee").strip().lower(),
            "department": emp.department or "General",
            "designation": emp.designation or "Employee",
            "email": emp_email or (f"{emp.emp_code.lower()}@laesfera.co" if emp.emp_code else ""),
            "contact_number": emp.mobile_no or "",
            "mobile": emp.mobile_no or "",
            "phone": emp.mobile_no or "",
            "mobile_no": emp.mobile_no or "",
            "location": f"{emp.city or 'Mumbai'}, {emp.state or 'IN'}" if (emp.city or emp.state) else (emp.branch_location or "Mumbai, IN"),
            "type": emp.employment_type or "Full-time",
            "status": emp.employment_status or "Active",
            "employment_status": emp.employment_status or "Active",
            "joining_date": emp.emp_join_date.strftime("%Y-%m-%d") if emp.emp_join_date else "",
            "joined": emp.emp_join_date.strftime("%Y-%m-%d") if emp.emp_join_date else "",
            "profile_image": img_url,
            "reporting_supervisor": emp.reporting_supervisor or ""
        })
    return res

# Returns detailed profile sections (personal, contact, employment, emergency) for the logged-in user.
# Inputs: current_user (Profile), db (Session). Output: Structured profile dict, or HTTP 404 if missing.
@router.get("/me")
def get_my_profile_endpoint(
    current_user: Profile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetches profile for currently logged in employee."""
    emp = current_user
    if not emp:
        raise HTTPException(status_code=404, detail="Profile not found")

    # Build display name and 2-letter initials while ignoring email values in name fields
    fn = (emp.first_name or "").strip()
    ln = (emp.last_name or "").strip()
    if "@" in fn: fn = ""
    if "@" in ln: ln = ""
    full_name = f"{fn} {ln}".strip()
    if not full_name:
        full_name = emp.emp_code or "Employee"
    initials = "".join([p[0] for p in full_name.split() if p])[:2].upper() or "EM"

    # Resolve reporting supervisor's full name from profile_master when configured
    mgr_name = emp.reporting_supervisor or "—"
    if emp.reporting_supervisor and emp.reporting_supervisor != "—":
        mgr_prof = db.query(Profile).filter(
            (Profile.emp_code == emp.reporting_supervisor) |
            (Profile.email.ilike(emp.reporting_supervisor))
        ).first()
        if mgr_prof:
            mgr_fn = (mgr_prof.first_name or "").strip()
            mgr_ln = (mgr_prof.last_name or "").strip()
            if mgr_fn or mgr_ln:
                mgr_name = f"{mgr_fn} {mgr_ln}".strip()

    # Default work location and normalize profile avatar URL
    loc = emp.branch_location or "Hyde Park, Saki Vihar Road, Mumbai"
    img_url = None
    if emp.profile_image:
        clean_p = emp.profile_image.replace('\\', '/').strip()
        img_url = clean_p if clean_p.startswith('/') else f"/{clean_p}"

    # Return flattened summary fields plus grouped sections for the Profile UI
    return {
        "id": emp.emp_code,
        "emp_code": emp.emp_code,
        "employeeId": emp.emp_code,
        "name": full_name,
        "fullName": full_name,
        "first_name": emp.first_name or "",
        "lastName": emp.last_name or "",
        "last_name": emp.last_name or "",
        "initials": initials,
        "role": emp.role or "employee",
        "designation": emp.designation or "Employee",
        "department": emp.department or "Operations",
        "email": emp.email or "",
        "contact": emp.mobile_no or "—",
        "mobile_no": emp.mobile_no or "—",
        "phone": emp.mobile_no or "—",
        "location": loc,
        "branch_location": loc,
        "reporting_supervisor": mgr_name,
        "reportingManager": mgr_name,
        "reportingManagerId": emp.reporting_supervisor or "",
        "status": "Active",
        "joined": emp.emp_join_date.strftime("%d %b %Y") if emp.emp_join_date else "—",
        "profile_image": img_url,
        "profileImage": img_url,
        "avatar": img_url,
        "avatar_url": img_url,
        "blood_group": emp.blood_group or "",
        "personal": {
            "Date of Birth": emp.dob.strftime("%d %b %Y") if emp.dob else "—",
            "Gender": emp.gender or "—",
            "Blood Group": emp.blood_group or "—",
            "Marital Status": emp.marital_status or "—",
            "Nationality": emp.country or "Indian"
        },
        "contact_info": {
            "Mobile Number": emp.mobile_no or "—",
            "Personal Email": emp.email or "—",
            "Work Email": emp.email or "—",
            "Current Address": loc,
            "Permanent Address": loc
        },
        "employment": {
            "Employee ID": emp.emp_code,
            "Date of Joining": emp.emp_join_date.strftime("%d %b %Y") if emp.emp_join_date else "—",
            "Department": emp.department or "Operations",
            "Designation": emp.designation or "Employee",
            "Reporting Manager": mgr_name,
            "Work Location": loc,
            "Employment Type": emp.employment_type or "Full-Time"
        },
        "emergency": {
            "Name": emp.father_name or emp.mother_name or "—",
            "Relationship": "Family" if (emp.father_name or emp.mother_name) else "—",
            "Phone Number": emp.family_contact or "—"
        }
    }


# Returns all employees who report directly to the currently logged-in user.
# Inputs: db (Session), current_user (Profile). Output: List of TeamMemberResponse models.
@router.get("/team/me", response_model=List[TeamMemberResponse])
def get_my_team(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user)
):
    # Query profiles whose reporting_supervisor matches current_user's emp_code
    team = db.query(Profile).filter(
        Profile.reporting_supervisor == current_user.emp_code
    ).all()
    return team

# Returns avatar image URL (with cache-busting timestamp) and name initials for the current user.
# Inputs: current_user (Profile). Output: dict with emp_code, name fields, initials, and image_url.
@router.get("/me/avatar")
def get_my_avatar(current_user: Profile = Depends(get_current_user)):
    image_url = None
    # Append current epoch timestamp so browsers reload newly uploaded avatars
    if current_user.profile_image:
        path = current_user.profile_image.replace("\\", "/")
        cache_buster = int(time.time())
        image_url = f"/{path.lstrip('/')}?t={cache_buster}"

    return {
        "emp_code": current_user.emp_code,
        "first_name": current_user.first_name,
        "last_name": current_user.last_name,
        "initials": f"{current_user.first_name[0] if current_user.first_name else ''}{(current_user.last_name[0] if current_user.last_name else '')}",
        "image_url": image_url
    }

# Lists employees whose designation is "Team Lead" for dropdown/assignment selectors.
# Inputs: db (Session), _user (Profile). Output: List of dicts with emp_code and full name.
@router.get("/team-leads/")
def get_team_leads(
    db: Session = Depends(get_db),
    _user: Profile = Depends(require_roles(["admin", "manager", "teamleader", "employee"])),
):
    # Fetch all profiles with Team Lead designation
    tls = db.query(Profile).filter(Profile.designation == "Team Lead").all()
    return [
        {
            "emp_code": emp.emp_code,
            "name": f"{emp.first_name or ''} {emp.last_name or ''}".strip(),
        }
        for emp in tls
    ]


# Aggregates headcount totals grouped by employment status and trainee designation.
# Inputs: db (Session), _user (Profile). Output: dict of counts (falls back to zeroes on error).
@router.get("/employees/stats")
def get_employee_stats(
    db: Session = Depends(get_db),
    _user: Profile = Depends(require_roles(["admin", "manager", "teamleader", "employee"])),
):
    # Query counts using case-insensitive pattern matching to tolerate spacing/casing differences
    try:
        total = db.query(Profile).count()
        
        full_time = db.query(Profile).filter(Profile.employment_status.ilike("%Full Time%")).count()
        contract = db.query(Profile).filter(Profile.employment_status.ilike("%Contract%")).count()
        probation = db.query(Profile).filter(Profile.employment_status.ilike("%Probation%")).count()
        new_emp = db.query(Profile).filter(Profile.designation.ilike("%Software Trainee%")).count()

        return {
            "total": total,
            "full_time": full_time,
            "contract": contract,
            "probation": probation,
            "new": new_emp
        }
    except Exception as e:
        print("Error fetching stats:", e)
        # Fallback so it never returns a completely broken object
        return {"total": 0, "full_time": 0, "contract": 0, "probation": 0, "new": 0}

# Fetches a single employee's full profile by emp_code or numeric ID, enriched with manager and personal info.
# Inputs: emp_code (str), db (Session). Output: dict of profile columns and formatted fields, or HTTP 404.
@router.get("/{emp_code}")
def get_profile_api(emp_code: str, db: Session = Depends(get_db)):
    # Look up employee by emp_code or numeric primary key ID
    user = db.query(Profile).filter(
        (Profile.emp_code == emp_code) | 
        (Profile.id == (int(emp_code) if emp_code.isdigit() else -1))
    ).first()
    
    if not user:
        raise HTTPException(status_code=404, detail="Profile not found")

    # Copy all ORM table column values into a mutable response dictionary
    profile_data = {c.name: getattr(user, c.name) for c in user.__table__.columns}
    
    # Build clean display name, stripping out email strings or duplicate first/last names
    fn = (user.first_name or "").strip()
    ln = (user.last_name or "").strip()
    if "@" in fn: fn = ""
    if "@" in ln: ln = ""
    
    if fn and ln:
        full_name = fn if fn.lower() == ln.lower() else f"{fn} {ln}".strip()
    else:
        full_name = fn or ln
        
    if not full_name or full_name == user.emp_code or "@" in full_name:
        full_name = user.emp_code or "Employee"

    # Look up reporting manager's full name if a supervisor code or email is stored
    mgr_name = user.reporting_supervisor or "—"
    if user.reporting_supervisor and user.reporting_supervisor != "—":
        mgr_prof = db.query(Profile).filter(
            (Profile.emp_code == user.reporting_supervisor) |
            (Profile.email.ilike(user.reporting_supervisor))
        ).first()
        if mgr_prof:
            mgr_fn = (mgr_prof.first_name or "").strip()
            mgr_ln = (mgr_prof.last_name or "").strip()
            if mgr_fn or mgr_ln:
                mgr_name = f"{mgr_fn} {mgr_ln}".strip()

    # Populate UI-friendly aliases and formatted personal details
    loc = user.branch_location or "Hyde Park, Saki Vihar Road, Mumbai"
    profile_data["name"] = full_name
    profile_data["fullName"] = full_name
    profile_data["employeeId"] = user.emp_code
    profile_data["location"] = loc
    profile_data["branch_location"] = loc
    profile_data["contact"] = user.mobile_no or "—"
    profile_data["phone"] = user.mobile_no or "—"
    profile_data["mobile_no"] = user.mobile_no or "—"
    profile_data["manager"] = mgr_name
    profile_data["reporting_supervisor"] = mgr_name
    profile_data["reportingManager"] = mgr_name
    profile_data["reportingManagerId"] = user.reporting_supervisor or ""
    profile_data["blood_group"] = getattr(user, "blood_group", "") or ""
    profile_data["personal"] = {
        "Date of Birth": user.dob.strftime("%d %b %Y") if user.dob else "—",
        "Gender": user.gender or "—",
        "Blood Group": getattr(user, "blood_group", "—") or "—",
        "Marital Status": user.marital_status or "—",
        "Nationality": user.country or "Indian"
    }

    # Normalize stored image path and append cache-buster query string
    if user.profile_image:
        path = user.profile_image.replace("\\", "/")
        profile_data["profile_image"] = f"/{path}?t={int(time.time())}"
    else:
        profile_data["profile_image"] = None

    return profile_data

# Updates an employee's profile fields using the profile service.
# Inputs: emp_code (str), payload (ProfileUpdateSchema), db (Session).
# Output: JSON dict with status, message, and updated data, or HTTP 404 on failure.
@router.put("/{emp_code}")
def update_profile_api(
    emp_code: str,
    payload: ProfileUpdateSchema,
    db: Session = Depends(get_db)
):
    # Support both Pydantic v2 (model_dump) and Pydantic v1 (dict) serialization
    try:
        data = payload.model_dump(exclude_unset=True)
    except AttributeError:
        data = payload.dict(exclude_unset=True)

    # Drop unset/None values before delegating update to profile_service
    clean_data = {k: v for k, v in data.items() if v is not None}
    updated_profile = update_profile(db, emp_code, clean_data)
    if not updated_profile:
        raise HTTPException(status_code=404, detail="Profile not found or update failed")
    return {"status": "success", "message": "Profile updated successfully", "data": updated_profile}


# Deletes an employee profile by employee code via profile_service.
# Inputs: emp_code (str), db (Session). Output: JSON success dict, or HTTP 404 if not found.
@router.delete("/{emp_code}")
def delete_profile_api(
    emp_code: str,
    db: Session = Depends(get_db)
):
    # Attempt deletion and raise 404 if no matching employee record existed
    success = delete_profile(db, emp_code)
    if not success:
        raise HTTPException(status_code=404, detail=f"Employee '{emp_code}' not found")
    return {"status": "success", "message": f"Employee '{emp_code}' deleted successfully"}
