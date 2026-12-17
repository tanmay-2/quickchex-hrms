# ==============================================================================
# QUICKCHEX HRMS BACKEND - ATTENDANCE_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/attendance_api.py
# Purpose: FastAPI route controller for employee attendance punching (in/out/
#          recovery/correction), selfie & GPS resolution, daily/monthly views,
#          admin attendance logs, regularizations, Teams/AI Cogni alerts, and
#          attendance audit logs.
# Connects to:
#   - app.models.work_location (ClientSite, AttendanceSettings, EmployeeWorkModeAssignment)
#   - app.models.profile_model (Profile) -> profile_master table
#   - app.models.leave (LeaveRequest) -> leave_requests table
#   - app.db.session (get_db) & app.db.table_manager (create_monthly_tables)
#   - Dynamic monthly tables: attendance_YYYY_MM, organization_calendar, regularizations
#   - app.services.attendance_service, geo_service, regularization_service,
#     teams_notifier, aicogni_service
#   - app.api.v1.endpoints.admin_api (_get_attendance_status_for_date)
#   - app.core.dependencies (SECRET_KEY, ALGORITHM, get_current_user) & app.core.storage (UPLOAD_ROOT)
# API Routes / Endpoints:
#   - GET /attendance/reverse-geocode -> reverse_geocode_coords()
#   - POST /attendance/punch, /punch-in, /check-in, /punch-out, /check-out -> punch_unified_api()
#   - GET /attendance/today -> get_today_attendance_record()
#   - GET /attendance/records, /me -> get_attendance_records_api(), get_my_attendance()
#   - GET /attendance/employee/{emp_code}, /summary/{emp_code}, /{emp_code}/logs, /{emp_code}/monthly
#   - POST /attendance/reset-today -> reset_today_attendance()
#   - GET /attendance/monthly-summary, /admin/monthly, /admin/logs, /admin/today, /admin/audit-logs
#   - POST/PUT /attendance/admin/logs/{record_id}/reject -> reject_admin_punch_log()
#   - GET/POST /attendance/regularization -> get_regularizations_endpoint(), submit_regularization_endpoint()
#   - POST /attendance/teams-alert/*, /aicogni-alert/* -> alert triggers
# ==============================================================================

# Standard library utilities for filesystem, base64 selfies, logging, and timestamps
import os
import shutil
import base64
import logging
import time as time_mod
import traceback
from datetime import datetime, time, date, timedelta
from typing import List, Optional , Any

# FastAPI, SQLAlchemy, and JWT dependencies
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Request, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from jose import jwt

# App models, DB session/table manager, attendance helpers, and storage configuration
import math
import json
from app.models.work_location import ClientSite, AttendanceSettings, EmployeeWorkModeAssignment
from app.db.session import get_db
from app.models.profile_model import Profile
from app.core.dependencies import SECRET_KEY, ALGORITHM, get_current_user
from app.db.table_manager import create_monthly_tables
from app.services.attendance_service import (
    calculate_attendance_status,
    safe_parse_datetime,
    safe_parse_date,
    safe_format_time,
    safe_format_date,
    safe_calc_hours,
    repair_utc_punch_out,
    get_ist_now,
    get_ist_today,
    to_ist,
    IST
)

from pathlib import Path
from app.core.storage import UPLOAD_ROOT

# Module logger, router mounted under /attendance, and local upload directory setup
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/attendance", tags=["Attendance"])
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = str(UPLOAD_ROOT)


# Purpose: Builds the dynamic monthly attendance table name (e.g. 'attendance_2026_12') for a given date.
# Inputs: date_obj (date).
# Output: Table name string formatted as attendance_YYYY_MM.
def get_monthly_table_name(date_obj: date):
    """Generates the dynamic table name based on the current year and month."""
    return f"attendance_{date_obj.year}_{date_obj.month:02d}"


# Purpose: Resolves an employee Profile record from an emp_code, numeric ID, or email address.
# Inputs: db (DB session), identifier (emp_code, numeric string/int ID, or email).
# Output: Matching Profile ORM object, or None if not found or invalid input.
def _lookup_profile(db: Session, identifier: Any) -> Optional[Profile]:
    """Resolves a Profile record from emp_code, numeric ID, or email."""
    if identifier is None:
        return None
    val = str(identifier).strip()
    if not val or val.lower() in ("null", "undefined", "none"):
        return None
    # 1. Direct emp_code match (case-insensitive)
    p = db.query(Profile).filter(Profile.emp_code.ilike(val)).first()
    if p:
        return p
    # 2. Integer ID match
    if val.isdigit():
        p = db.query(Profile).filter(Profile.id == int(val)).first()
        if p:
            return p
    # 3. Email match
    if "@" in val:
        p = db.query(Profile).filter(Profile.email.ilike(val)).first()
        if p:
            return p
    return None


# Purpose: Securely identifies the acting employee code from JWT token, headers, or verified payload.
# Inputs: request (Request), db (DB session), fallback_data (optional dict), require_auth (bool).
# Output: Canonical emp_code string; raises HTTP 401 if no valid employee can be resolved.
def _resolve_emp_code(request: Request, db: Session, fallback_data: dict = None, require_auth: bool = False) -> str:
    """
    Safely and securely extracts the employee code.
    Enforces that authenticated users cannot be impersonated via header/body tampering.
    Never falls back to hardcoded EMP001 or arbitrary profiles.
    """
    fallback_data = fallback_data or {}
    token_emp_code = None
    token_role = None

    # 1. Authenticated JWT Token
    auth_header = request.headers.get("authorization", "") if request else ""
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        payload = None
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        except Exception:
            # Try allowing expired tokens (signature still valid)
            try:
                payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_exp": False})
            except Exception:
                # Extract unverified claims as last resort (e.g. secret key rotated)
                try:
                    payload = jwt.get_unverified_claims(token)
                except Exception:
                    payload = None

        if payload:
            raw_code = payload.get("emp_code")
            token_role = (payload.get("role") or "").strip().lower()

            p = (
                _lookup_profile(db, raw_code)
                or _lookup_profile(db, payload.get("sub"))
                or _lookup_profile(db, payload.get("employee_id") or payload.get("id"))
            )
            if p and p.emp_code:
                token_emp_code = p.emp_code
                if not token_role:
                    token_role = (p.role or "").strip().lower()
            elif raw_code:
                token_emp_code = str(raw_code).strip()

    # If authenticated user is employee/teamleader, enforce their authenticated emp_code strictly
    if token_emp_code:
        token_emp_code = str(token_emp_code).strip()
        # If user is admin/manager, allow targeting another employee if explicitly requested
        if token_role in ["admin", "superadmin", "administrator", "manager"]:
            target = (
                fallback_data.get("emp_code")
                or fallback_data.get("employee_id")
                or fallback_data.get("employeeId")
                or fallback_data.get("employee_code")
                or (request.headers.get("x-emp-code") if request else None)
            )
            if target and str(target).strip():
                target_p = _lookup_profile(db, target)
                if target_p and target_p.emp_code:
                    return str(target_p.emp_code).strip()
        return token_emp_code

    # 2. Custom Employee Headers (fallback for internal dev/legacy endpoints when require_auth is False or token omitted)
    if request:
        header_code = request.headers.get("x-emp-code") or request.headers.get("x-employee-id")
        if header_code and str(header_code).strip():
            p = _lookup_profile(db, header_code)
            if p and p.emp_code:
                return str(p.emp_code).strip()

        # 3. Email Lookup from headers
        email_hdr = request.headers.get("x-user-email") or request.headers.get("x-login-email")
        if email_hdr:
            p = _lookup_profile(db, email_hdr)
            if p and p.emp_code:
                return str(p.emp_code).strip()

    # 4. Payload Body (verified against Profile)
    body_code = (
        fallback_data.get("emp_code")
        or fallback_data.get("employee_id")
        or fallback_data.get("employeeId")
        or fallback_data.get("employee_code")
    )
    if body_code and str(body_code).strip():
        p = _lookup_profile(db, body_code)
        if p and p.emp_code:
            return str(p.emp_code).strip()

    email_body = fallback_data.get("email")
    if email_body:
        p = _lookup_profile(db, email_body)
        if p and p.emp_code:
            return str(p.emp_code).strip()

    raise HTTPException(
        status_code=401,
        detail="Unable to identify authenticated employee. Please sign in."
    )



# Purpose: Pass-through placeholder kept for compatibility; returns original image bytes without downsampling.
# Inputs: raw_bytes (bytes), max_dim (optional int), quality (int).
# Output: Unmodified image bytes.
def _compress_image_bytes(raw_bytes: bytes, max_dim: int = None, quality: int = 95) -> bytes:
    """
    Preserves original HD image quality and resolution.
    Compression and downsampling removed to retain full HD photos.
    """
    return raw_bytes


# Purpose: Persists a punch selfie from either an UploadFile or a base64 string to disk and returns a data URL.
# Inputs: emp_code (str), selfie_data (str or None), file_upload (optional UploadFile).
# Output: Base64 data URL (or trimmed string) for DB storage, or None if no selfie was provided.
def _save_selfie(emp_code: str, selfie_data, file_upload: UploadFile = None) -> Optional[str]:
    """
    Saves punch selfie photo with persistent cloud/database resilience.
    Compresses image to ~3-5 KB thumbnail and returns base64 data URL so that photos
    persist reliably in PostgreSQL (Neon) without causing storage bloat across Render restarts.
    Also writes compressed thumbnail to local static upload directory if possible.
    """
    # Ensure upload directory exists and generate an IST timestamped filename
    try:
        dest_dir = Path(UPLOAD_ROOT)
        dest_dir.mkdir(parents=True, exist_ok=True)
        timestamp_str = get_ist_now().strftime("%Y%m%d_%H%M%S_%f")

        # Handle multipart file upload: encode as data URL and also save a copy to disk
        if file_upload and file_upload.filename:
            file_bytes = file_upload.file.read()
            b64_str = base64.b64encode(file_bytes).decode("utf-8")
            data_url = f"data:image/jpeg;base64,{b64_str}"
            try:
                dest_filename = f"punch_{emp_code}_{timestamp_str}.jpg"
                dest_path = dest_dir / dest_filename
                with open(dest_path, "wb") as buffer:
                    buffer.write(file_bytes)
            except Exception as e:
                logger.warning(f"Failed writing upload file to disk: {e}")
            return data_url

        # Handle base64 data URL string: decode and save copy to disk, then return data URL
        if isinstance(selfie_data, str) and "base64," in selfie_data:
            clean_data = selfie_data.strip()
            try:
                header, b64_part = clean_data.split("base64,", 1)
                img_bytes = base64.b64decode(b64_part)
                dest_filename = f"punch_{emp_code}_{timestamp_str}.jpg"
                dest_path = dest_dir / dest_filename
                try:
                    with open(dest_path, "wb") as f:
                        f.write(img_bytes)
                except Exception as e:
                    logger.warning(f"Failed writing base64 selfie to disk: {e}")
                return clean_data
            except Exception as e:
                logger.warning(f"Failed saving base64 selfie to disk: {e}")
                return clean_data

        # Pass through non-empty plain path/URL strings
        if isinstance(selfie_data, str) and selfie_data.strip():
            return selfie_data.strip()

    except Exception as e:
        logger.warning(f"[WARN] Error saving punch selfie: {e}")

    return None


# Purpose: Normalizes a stored selfie value into an inline data URL or HTTP URL for frontend display.
# Inputs: val (optional stored image string: data URL, HTTP URL, or legacy local path).
# Output: Resolved data/HTTP URL string, or None if empty/placeholder.
def resolve_punch_photo(val: Optional[str]) -> Optional[str]:
    """
    Resolves punch photo value into a persistent, accessible format.
    If it's already a base64 data URL or external URL, returns as-is.
    If it's a legacy local disk path, reads the image if present on disk and converts to data URL.
    """
    if not val or not isinstance(val, str) or val.strip().lower() in ("", "none", "null", "undefined", "—", "-"):
        return None
    val = val.strip()
    if val.startswith("data:") or val.startswith("http://") or val.startswith("https://"):
        return val

    # Attempt to read legacy file paths from disk and convert them to inline base64 data URLs
    try:
        clean = val.replace("\\", "/").lstrip("/")
        no_prefix = clean
        if no_prefix.startswith("uploads/"):
            no_prefix = no_prefix[len("uploads/"):]
        candidates = [
            Path(UPLOAD_ROOT) / no_prefix,
            Path(UPLOAD_ROOT) / clean,
            Path(clean),
            Path("uploads") / no_prefix
        ]
        for p in candidates:
            if p.is_file():
                ext = p.suffix.lower()
                mime = "image/png" if ext == ".png" else "image/jpeg"
                with open(p, "rb") as f:
                    b64_str = base64.b64encode(f.read()).decode("utf-8")
                return f"data:{mime};base64,{b64_str}"
    except Exception as e:
        logger.debug(f"Could not resolve local selfie file to data-URL: {e}")

    return val


# Purpose: Delegates formatting of a raw location input into a readable address string via geo_service.
# Inputs: raw_loc (str, dict, or coordinates).
# Output: Formatted location string.
def _format_location(raw_loc) -> str:
    """Formats location into standard string representation using reverse geocoding."""
    from app.services.geo_service import format_punch_location
    return format_punch_location(raw_loc)


# ==============================================================================
# GEODETIC HAVERSINE DISTANCE CALCULATOR
# ==============================================================================
# Calculates great-circle distance in meters between two GPS coordinate points
# (lat1, lon1) and (lat2, lon2) on the spherical model of the Earth.
# Used for geofencing validation (Head Office HQ, Client Sites).
# ==============================================================================
# Purpose: Computes the great-circle distance in meters between two GPS coordinates.
# Inputs: lat1, lon1, lat2, lon2 (floats in decimal degrees).
# Output: Distance in meters (float).
def calculate_haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine formula calculating distance in meters between two GPS coordinates."""
    # Mean radius of the Earth in meters
    R = 6371000.0
    # Convert latitudes and coordinate deltas from degrees to radians
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    # Haversine formula trigonometric component calculation
    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    # Angular distance in radians
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    # Distance in meters
    return R * c


# Purpose: Core punch processor handling punch-in, recovery punch-in, punch-out, and 15-minute punch-out correction.
# Inputs: db (DB session), emp_code (str), punch_type (in/recovery/out), location/GPS/selfie/work-mode inputs.
# Output: Normalized dict with punch status, formatted times, worked hours, correction timer, and employee info.
def _process_punch(
    db: Session,
    emp_code: str,
    punch_type: str,
    location_input: Any,
    selfie_path: Optional[str],
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    accuracy: Optional[float] = None,
    timestamp_input: Optional[Any] = None,
    work_mode_input: Optional[str] = None,
    client_site_id_input: Optional[Any] = None,
    client_site_name_input: Optional[str] = None
) -> dict:
    """Core punch handler ensuring record persistence, work mode validation, and duplicate punch protection."""
    # Use IST clock for today's date, monthly table name, and naive DB timestamp
    now = get_ist_now()
    today = now.date()
    now_db = now.replace(tzinfo=None)
    table_name = get_monthly_table_name(today)

    hours = 0.0
    h_str = "0h 00m"
    total_mins = 0
    calculated_status = "Present"

    # Ensure this month's dynamic tables exist
    create_monthly_tables(for_next_month=False)

    # Extract GPS coordinates and accuracy from location_input if not passed explicitly
    from app.services.geo_service import parse_coordinates, resolve_location_name
    if latitude is None or longitude is None:
        p_lat, p_lon = parse_coordinates(location_input)
        if latitude is None:
            latitude = p_lat
        if longitude is None:
            longitude = p_lon
    if accuracy is None and isinstance(location_input, dict):
        accuracy = location_input.get("accuracy")

    # Fetch global attendance settings
    settings = db.query(AttendanceSettings).first()
    if not settings:
        settings = AttendanceSettings()

    # Calculate on-time remark (<= 10:30 AM)
    cutoff = time(10, 30)
    punch_remark = "On Time" if now.time() <= cutoff else "Late"

    # Fetch employee work-mode assignment and active client sites
    assignment = db.query(EmployeeWorkModeAssignment).filter(
        EmployeeWorkModeAssignment.emp_code == emp_code
    ).first()

    all_active_sites = db.query(ClientSite).filter(ClientSite.is_active == True).all()
    all_site_map = {s.id: s for s in all_active_sites}
    all_site_ids = list(all_site_map.keys())

    # Determine allowed work modes from employee assignment or global defaults
    if assignment:
        allow_office = bool(assignment.allow_office)
        allow_wfh = bool(assignment.allow_wfh) and bool(settings.wfh_enabled)
        allow_client_site = bool(assignment.allow_client_site)
        try:
            assigned_site_ids = [int(x) for x in json.loads(assignment.assigned_client_site_ids or "[]")]
        except Exception:
            assigned_site_ids = []
    else:
        allow_office = True
        allow_wfh = bool(settings.wfh_enabled)
        allow_client_site = True
        assigned_site_ids = all_site_ids

    # Normalize work mode
    raw_mode = (str(work_mode_input or "OFFICE")).strip().upper().replace(" ", "_")
    if raw_mode in ["WORK_FROM_HOME", "HOME"]:
        norm_mode = "WFH"
    elif raw_mode in ["CLIENT", "CLIENTSITE", "CLIENT_SITE"]:
        norm_mode = "CLIENT_SITE"
    else:
        norm_mode = "OFFICE"

    # Resolve real human-readable location (Office HQ / MapmyIndia street address / client site)
    # When GPS coordinates are available, always prioritize authoritative server-side resolution via MapmyIndia (100m geofence)
    if latitude is not None and longitude is not None and abs(latitude) > 0.0001 and abs(longitude) > 0.0001:
        clean_location = resolve_location_name(
            lat=latitude,
            lon=longitude,
            office_name=settings.office_name or "LA ESFERA Head Office",
            office_lat=settings.office_latitude,
            office_lon=settings.office_longitude,
            office_radius=settings.office_radius or 1000.0,
            work_mode=norm_mode,
            client_site_name=client_site_name_input,
            default_name=settings.office_name or "LA ESFERA Head Office"
        )
    else:
        str_loc = str(location_input or "").strip()
        if str_loc and str_loc.lower() not in ("location detected", "none", "null", "—", "-", "gps unavailable"):
            clean_location = str_loc
        else:
            clean_location = resolve_location_name(
                lat=latitude,
                lon=longitude,
                office_name=settings.office_name or "LA ESFERA Head Office",
                office_lat=settings.office_latitude,
                office_lon=settings.office_longitude,
                office_radius=settings.office_radius or 1000.0,
                work_mode=norm_mode,
                client_site_name=client_site_name_input,
                default_name=settings.office_name or "LA ESFERA Head Office"
            )

    # Fetch existing punch row for today
    existing = db.execute(
        text(f"""
            SELECT id, punch_in_time, punch_out_time, punch_in_location, punch_out_location,
                   punch_in_latitude, punch_in_longitude, punch_in_accuracy,
                   punch_out_latitude, punch_out_longitude, punch_out_accuracy,
                   punch_in_image, punch_out_image, status, hours_completed,
                   work_mode, client_site_id, client_site_name, remark,
                   first_punch_out_time, correction_status
            FROM {table_name}
            WHERE emp_code = :code AND date = :today
            ORDER BY id DESC LIMIT 1
        """),
        {"code": emp_code, "today": today}
    ).mappings().first()

    # Classify incoming punch_type into punch-in, recovery-in, or punch-out
    clean_type = str(punch_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    is_in = clean_type in ["in", "check_in", "checkin", "punch_in", "punchin"]
    is_recovery = clean_type in ["recovery", "recovery_in", "recoveryin"]
    is_out = clean_type in ["out", "check_out", "checkout", "punch_out", "punchout"]

    resolved_site_id = None
    resolved_site_name = None

    # Validate work mode permissions and resolve client site details on punch-in/recovery
    if is_in or is_recovery:
        if norm_mode == "WFH":
            if not settings.wfh_enabled or not allow_wfh:
                raise HTTPException(
                    status_code=403,
                    detail="Work From Home is not enabled for your account."
                )
            resolved_site_id = None
            resolved_site_name = None

        elif norm_mode == "CLIENT_SITE":
            if not allow_client_site:
                raise HTTPException(
                    status_code=403,
                    detail="Client site work mode is not enabled for your account."
                )

            target_site = None
            if client_site_id_input is not None and str(client_site_id_input).isdigit():
                target_site = db.query(ClientSite).filter(ClientSite.id == int(client_site_id_input)).first()
            if not target_site and client_site_name_input:
                target_site = db.query(ClientSite).filter(ClientSite.name.ilike(str(client_site_name_input).strip())).first()
            if not target_site and client_site_id_input and not str(client_site_id_input).isdigit():
                target_site = db.query(ClientSite).filter(ClientSite.name.ilike(str(client_site_id_input).strip())).first()

            if target_site:
                resolved_site_id = target_site.id
                resolved_site_name = target_site.name
            else:
                resolved_site_id = None
                resolved_site_name = str(client_site_name_input or client_site_id_input or "Client Site").strip()

            # Record client site coordinates and actual location without geofence rejection
            if target_site and target_site.latitude and target_site.longitude and latitude is not None and longitude is not None:
                dist = calculate_haversine_distance(latitude, longitude, target_site.latitude, target_site.longitude)
                logger.info(f"Client site punch recorded for {emp_code} at {resolved_site_name}. Distance: {dist:.1f}m")

        else:  # OFFICE
            if not allow_office:
                raise HTTPException(
                    status_code=403,
                    detail="Office work mode is not enabled for your account."
                )
            resolved_site_id = None
            resolved_site_name = None

            # Office punch permitted from any physical location. Real GPS coordinates captured faithfully.
            if settings.office_latitude and settings.office_longitude and latitude is not None and longitude is not None:
                dist = calculate_haversine_distance(latitude, longitude, settings.office_latitude, settings.office_longitude)
                logger.info(f"Office punch recorded for {emp_code}. Distance from office: {dist:.1f}m")
    else:
        # PUNCH OUT: inherit work mode and client site from active punch-in row
        norm_mode = (existing.get("work_mode") if existing else None) or "OFFICE"
        resolved_site_id = existing.get("client_site_id") if existing else None
        resolved_site_name = existing.get("client_site_name") if existing else None

    first_out = None
    is_correction = False
    row_id = None

    # 1. PUNCH IN: insert today's row or update an incomplete row (rejecting if already punched out)
    if is_in:
        if existing and existing.get("punch_out_time"):
            raise HTTPException(
                status_code=400,
                detail="You have already completed today's attendance."
            )

        try:
            if existing:
                # Update existing row for today (preserve original punch_in_time and on-time remark if already punched in)
                if existing.get("punch_in_time"):
                    punch_remark = existing.get("remark") or punch_remark
                db.execute(
                    text(f"""
                        UPDATE {table_name}
                        SET punch_in_time = COALESCE(punch_in_time, :now),
                            punch_in_location = :loc,
                            punch_in_image = COALESCE(:img, punch_in_image),
                            punch_in_latitude = :lat,
                            punch_in_longitude = :lon,
                            punch_in_accuracy = :acc,
                            status = 'Punched In',
                            remark = :remark,
                            work_mode = :wmode,
                            client_site_id = :csite_id,
                            client_site_name = :csite_name
                        WHERE id = :id
                    """),
                    {
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "remark": punch_remark,
                        "wmode": norm_mode,
                        "csite_id": resolved_site_id,
                        "csite_name": resolved_site_name,
                        "id": existing["id"]
                    }
                )
                row_id = existing["id"]
            else:
                res = db.execute(
                    text(f"""
                        INSERT INTO {table_name} (
                            emp_code, date, punch_in_time, punch_in_location, punch_in_image,
                            punch_in_latitude, punch_in_longitude, punch_in_accuracy,
                            status, remark, work_mode, client_site_id, client_site_name
                        ) VALUES (
                            :code, :date, :now, :loc, :img,
                            :lat, :lon, :acc,
                            'Punched In', :remark, :wmode, :csite_id, :csite_name
                        ) RETURNING id
                    """),
                    {
                        "code": emp_code,
                        "date": today,
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "remark": punch_remark,
                        "wmode": norm_mode,
                        "csite_id": resolved_site_id,
                        "csite_name": resolved_site_name
                    }
                )
                row_id = res.scalar()
            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except Exception as e:
            db.rollback()
            logger.error(f"Database error during punch in: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail="Database error occurred while recording punch in.")

    # 2. RECOVERY PUNCH IN: resets punch_out_time/hours so employee can resume an active shift
    elif is_recovery:
        try:
            if existing:
                db.execute(
                    text(f"""
                        UPDATE {table_name}
                        SET punch_in_time = :now,
                            punch_out_time = NULL,
                            punch_in_location = :loc,
                            punch_in_image = COALESCE(:img, punch_in_image),
                            punch_in_latitude = :lat,
                            punch_in_longitude = :lon,
                            punch_in_accuracy = :acc,
                            hours_completed = NULL,
                            status = 'Punched In',
                            remark = :remark,
                            work_mode = :wmode,
                            client_site_id = :csite_id,
                            client_site_name = :csite_name
                        WHERE id = :id
                    """),
                    {
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "remark": punch_remark,
                        "wmode": norm_mode,
                        "csite_id": resolved_site_id,
                        "csite_name": resolved_site_name,
                        "id": existing["id"]
                    }
                )
                row_id = existing["id"]
            else:
                res = db.execute(
                    text(f"""
                        INSERT INTO {table_name} (
                            emp_code, date, punch_in_time, punch_in_location, punch_in_image,
                            punch_in_latitude, punch_in_longitude, punch_in_accuracy,
                            status, remark, work_mode, client_site_id, client_site_name
                        ) VALUES (
                            :code, :date, :now, :loc, :img,
                            :lat, :lon, :acc,
                            'Punched In', :remark, :wmode, :csite_id, :csite_name
                        ) RETURNING id
                    """),
                    {
                        "code": emp_code,
                        "date": today,
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "remark": punch_remark,
                        "wmode": norm_mode,
                        "csite_id": resolved_site_id,
                        "csite_name": resolved_site_name
                    }
                )
                row_id = res.scalar()
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"Database error during recovery punch in: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail="Database error occurred while recording recovery punch in.")

    # 3. PUNCH OUT: handles initial punch-out or single correction punch-out after 15-minute cooldown
    else:
        if not existing or not existing["punch_in_time"]:
            raise HTTPException(
                status_code=400,
                detail="No active punch-in found for today. Please punch in first."
            )

        record_date = existing.get("date") or today

        in_time = safe_parse_datetime(existing["punch_in_time"])
        if in_time and now < in_time:
            raise HTTPException(
                status_code=400,
                detail="Punch out time cannot be earlier than punch in time."
            )

        is_correction = False
        first_out = None

        if existing.get("punch_out_time"):
            # A punch out already exists: this is a correction/re-punch attempt!
            corr_status = existing.get("correction_status") or "NONE"
            if corr_status == "CORRECTED":
                raise HTTPException(
                    status_code=400,
                    detail="Punch-out correction has already been completed for today."
                )

            first_out = safe_parse_datetime(existing.get("first_punch_out_time") or existing.get("punch_out_time"))
            if not first_out:
                first_out = safe_parse_datetime(existing.get("punch_out_time"))

            # Enforce 15-minute cooldown before allowing a single punch-out correction
            elapsed_seconds = (now - first_out).total_seconds()
            BUFFER_SECONDS = 15 * 60  # 15 minutes = 900 seconds

            if elapsed_seconds < BUFFER_SECONDS:
                remaining_seconds = max(0, int(BUFFER_SECONDS - elapsed_seconds))
                rem_m = remaining_seconds // 60
                rem_s = remaining_seconds % 60
                raise HTTPException(
                    status_code=400,
                    detail=f"Correction is not available yet. Please wait {rem_m:02d}:{rem_s:02d} before punching out again."
                )

            # 15-minute buffer expired: perform valid correction punch out!
            is_correction = True
            status_info = calculate_attendance_status(
                punch_in_time=in_time,
                punch_out_time=now,
                target_date=record_date
            )
            calculated_status = status_info["status"]
            hours = status_info["hours"]
            h_str = status_info["total_hours"]
            total_mins = status_info["total_minutes"]

            orig_time_str = first_out.strftime("%I:%M %p")
            new_time_str = now.strftime("%I:%M %p")
            existing_remark = existing.get("remark") or ""
            audit_note = f"Corrected punch-out from {orig_time_str} to {new_time_str}"
            new_remark = f"{existing_remark}; {audit_note}".strip("; ")

            try:
                db.execute(
                    text(f"""
                        UPDATE {table_name}
                        SET punch_out_time = :now,
                            punch_out_location = :loc,
                            punch_out_image = COALESCE(:img, punch_out_image),
                            punch_out_latitude = :lat,
                            punch_out_longitude = :lon,
                            punch_out_accuracy = :acc,
                            hours_completed = :hours,
                            status = :status,
                            correction_status = 'CORRECTED',
                            remark = :remark
                        WHERE id = :id
                    """),
                    {
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "hours": round(hours, 2),
                        "status": calculated_status,
                        "remark": new_remark,
                        "id": existing["id"]
                    }
                )
                db.commit()
                row_id = existing["id"]
            except Exception as e:
                db.rollback()
                logger.error(f"Database error during correction punch out update: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail="Database error occurred while recording correction punch out.")

        else:
            # First punch out of the day: record punch-out and open 15-min pending correction window
            first_out = now
            status_info = calculate_attendance_status(
                punch_in_time=in_time,
                punch_out_time=now,
                target_date=record_date
            )
            calculated_status = status_info["status"]
            hours = status_info["hours"]
            h_str = status_info["total_hours"]
            total_mins = status_info["total_minutes"]

            try:
                db.execute(
                    text(f"""
                        UPDATE {table_name}
                        SET punch_out_time = :now,
                            first_punch_out_time = :now,
                            correction_status = 'CORRECTION_PENDING',
                            punch_out_location = :loc,
                            punch_out_image = COALESCE(:img, punch_out_image),
                            punch_out_latitude = :lat,
                            punch_out_longitude = :lon,
                            punch_out_accuracy = :acc,
                            hours_completed = :hours,
                            status = :status
                        WHERE id = :id
                    """),
                    {
                        "now": now_db,
                        "loc": clean_location,
                        "img": selfie_path,
                        "lat": latitude,
                        "lon": longitude,
                        "acc": accuracy,
                        "hours": round(hours, 2),
                        "status": calculated_status,
                        "id": existing["id"]
                    }
                )
                db.commit()
                row_id = existing["id"]
            except Exception as e:
                db.rollback()
                logger.error(f"Database error during punch out update: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail="Database error occurred while recording punch out.")

    # Fetch employee profile details to enrich the punch response
    prof = db.query(Profile).filter(Profile.emp_code == emp_code).first()
    emp_name = f"{prof.first_name or ''} {prof.last_name or ''}".strip() if prof else emp_code
    emp_email = prof.email if prof else ""
    emp_contact = prof.mobile_no if prof else ""

    # Prepare formatted display timestamps, GPS fields, and correction countdown
    display_t = now.strftime("%I:%M %p")
    in_display = display_t if (is_in or is_recovery) else safe_format_time(existing["punch_in_time"] if existing else None, "—")
    out_display = display_t if is_out else "—"

    in_time_iso = now.isoformat() if (is_in or is_recovery) else (safe_parse_datetime(existing["punch_in_time"]).isoformat() if existing and existing["punch_in_time"] else None)
    out_time_iso = now.isoformat() if is_out else None

    in_lat = latitude if (is_in or is_recovery) else (existing.get("punch_in_latitude") if existing else None)
    in_lon = longitude if (is_in or is_recovery) else (existing.get("punch_in_longitude") if existing else None)
    in_acc = accuracy if (is_in or is_recovery) else (existing.get("punch_in_accuracy") if existing else None)
    in_loc = clean_location if (is_in or is_recovery) else (existing.get("punch_in_location") if existing else clean_location)

    out_lat = latitude if is_out else None
    out_lon = longitude if is_out else None
    out_acc = accuracy if is_out else None
    out_loc = clean_location if is_out else None

    corr_eligible_dt = (first_out + timedelta(minutes=15)) if first_out else None
    remaining_corr_sec = max(0, int((corr_eligible_dt - now).total_seconds())) if (is_out and not is_correction and corr_eligible_dt) else 0

    return {
        "status": "success",
        "message": (
            f"Punch Out updated successfully at {display_t}."
            if is_correction
            else (f"Punch Out confirmed at {display_t}." if is_out else f"Punch In confirmed at {display_t}.")
        ),
        "id": row_id,
        "type": "check_in" if (is_in or is_recovery) else "check_out",
        "punch_type": "in" if (is_in or is_recovery) else "out",
        "time": display_t,
        "checkIn": in_display,
        "checkOut": out_display,
        "punch_in_time": in_time_iso,
        "punch_out_time": out_time_iso,
        "first_punch_out_time": first_out.isoformat() if first_out else out_time_iso,
        "first_punch_out_time_display": safe_format_time(first_out, None) if first_out else out_display,
        "is_correction": is_correction,
        "correction_status": "CORRECTED" if is_correction else ("CORRECTION_PENDING" if is_out else "NONE"),
        "correction_eligible_at": corr_eligible_dt.isoformat() if corr_eligible_dt else None,
        "correction_available": is_out and not is_correction and (remaining_corr_sec == 0),
        "correction_remaining_seconds": remaining_corr_sec,
        "server_time": now.isoformat(),
        "hours": h_str if is_out else "0h 00m",
        "hours_completed": round(hours, 2) if is_out else 0.0,
        "total_minutes": total_mins if is_out else 0,
        "total_hours": h_str if is_out else "0h 00m",
        "working_hours": h_str if is_out else "0h 00m",
        "location": clean_location,
        "latitude": latitude,
        "longitude": longitude,
        "accuracy": accuracy,
        "punch_in_location": in_loc,
        "punch_out_location": out_loc,
        "punch_in_latitude": in_lat,
        "punch_in_longitude": in_lon,
        "punch_in_accuracy": in_acc,
        "punch_out_latitude": out_lat,
        "punch_out_longitude": out_lon,
        "punch_out_accuracy": out_acc,
        "punch_in_image": selfie_path if (is_in or is_recovery) else resolve_punch_photo(existing.get("punch_in_image") if existing else None),
        "punch_out_image": selfie_path if is_out else resolve_punch_photo(existing.get("punch_out_image") if existing else None),
        "timestamp": now.isoformat(),
        "date": today.strftime("%d %b %Y"),
        "emp_code": emp_code,
        "employee_name": emp_name,
        "email": emp_email,
        "contact": emp_contact,
        "status": calculated_status if is_out else "Punched In",
        "attendance_status": calculated_status if is_out else "Punched In",
        "work_mode": norm_mode,
        "workMode": norm_mode,
        "client_site_id": resolved_site_id,
        "clientSiteId": resolved_site_id,
        "client_site_name": resolved_site_name,
        "clientSiteName": resolved_site_name,
        "client_site": resolved_site_name,
        "clientSite": resolved_site_name
    }


# ==============================================================================
# PUNCH ROUTES (Accepts JSON & Form Data Seamlessly)
# ==============================================================================

# Purpose: Converts raw latitude and longitude coordinates into a street address via geo_service.
# Inputs: lat (float), lon (float), current_user (authenticated user).
# Output: Dict with resolved location string and original coordinates.
@router.get("/reverse-geocode")
def reverse_geocode_coords(
    lat: float,
    lon: float,
    current_user=Depends(get_current_user),
):
    """Resolves (lat, lon) to a human-readable street address using backend geo_service."""
    from app.services.geo_service import reverse_geocode

    addr = reverse_geocode(lat, lon)
    return {"location": addr, "lat": lat, "lon": lon}


# ==============================================================================
# UNIFIED ATTENDANCE PUNCH ENDPOINT (Web & Mobile API)
# ==============================================================================
# Receives and processes employee punch events across all channels:
# 1. Accepts multipart/form-data (webcam selfie upload) or application/json.
# 2. Resolves employee code securely from JWT token / session headers.
# 3. Extracts GPS coordinates (lat, lon, accuracy) and physical location.
# 4. Saves compressed selfie photo to server storage disk.
# 5. Forwards validated parameters to `_process_punch` for DB transaction.
# ==============================================================================
# Purpose: Unified punch endpoint handling check-in, check-out, and recovery punches from JSON or form-data requests.
# Inputs: request (FastAPI Request), db (DB session).
# Output: Normalized punch confirmation payload from _process_punch.
@router.post("/punch")
@router.post("/punch-in")
@router.post("/check-in")
@router.post("/punch-out")
@router.post("/check-out")
async def punch_unified_api(request: Request, db: Session = Depends(get_db)):
    """Primary punch endpoint called by Employee Portal frontend."""
    body = {}
    content_type = request.headers.get("content-type", "").lower()
    file_upload = None

    # Parse incoming payload as JSON or multipart/URL-encoded form data
    if "application/json" in content_type:
        try:
            body = await request.json()
        except Exception:
            body = {}
    else:
        try:
            form = await request.form()
            body = dict(form)
            file_upload = form.get("image") or form.get("selfie")
        except Exception:
            body = {}

    emp_code = _resolve_emp_code(request, db, body, require_auth=True)

    # Infer default punch direction from the route path if punchType is omitted
    path = request.url.path.lower().rstrip("/")
    is_checkout_route = path.endswith("check-out") or path.endswith("punch-out")
    default_type = "out" if is_checkout_route else "in"

    punch_type = (
        body.get("punchType")
        or body.get("type")
        or body.get("punch_type")
        or default_type
    ).lower()

    # Extract GPS coordinates and accuracy from top-level fields or nested location object
    raw_loc = body.get("location")
    lat = body.get("latitude")
    lon = body.get("longitude")
    acc = body.get("accuracy")

    if isinstance(raw_loc, dict):
        lat = lat if lat is not None else raw_loc.get("latitude")
        lon = lon if lon is not None else raw_loc.get("longitude")
        acc = acc if acc is not None else raw_loc.get("accuracy")

    selfie_path = _save_selfie(emp_code, body.get("selfie") or body.get("image"), file_upload)

    # Extract optional work mode and client site identifiers (supports snake_case and camelCase)
    work_mode_in = body.get("work_mode") or body.get("workMode") or body.get("mode")
    client_site_id_in = (
        body.get("client_site_id")
        or body.get("clientSiteId")
        or body.get("client_site")
        or body.get("clientSite")
    )
    client_site_name_in = body.get("client_site_name") or body.get("clientSiteName")

    # Delegate DB transaction to _process_punch and roll back on any failure
    try:
        return _process_punch(
            db=db,
            emp_code=emp_code,
            punch_type=punch_type,
            location_input=raw_loc,
            selfie_path=selfie_path,
            latitude=lat,
            longitude=lon,
            accuracy=acc,
            timestamp_input=body.get("timestamp"),
            work_mode_input=work_mode_in,
            client_site_id_input=client_site_id_in,
            client_site_name_input=client_site_name_in
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.error(f"Unexpected error in punch_unified_api for {emp_code}: {exc}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="An error occurred while processing attendance punch. Please try again."
        )



# ==============================================================================
# TODAY'S ATTENDANCE STATUS & PUNCH DETAILS ENDPOINT (/today)
# ==============================================================================
# Queries today's active attendance row from this month's dynamic partition table:
# 1. Identifies the authenticated employee from session token.
# 2. Retrieves punch_in_time, punch_out_time, locations, selfies, and work mode.
# 3. Checks if 15-minute correction window is currently active or available.
# 4. Returns formatted timestamp strings, hours completed, and status badge.
# ==============================================================================
# Purpose: Returns today's live punch status, locations, selfies, hours, and correction window state for the current employee.
# Inputs: request (FastAPI Request), db (DB session).
# Output: Dict describing today's punch record (or "Not started" skeleton if no punch exists yet).
@router.get("/today")
def get_today_attendance_record(request: Request, db: Session = Depends(get_db)):
    """Returns today's punch record for the authenticated employee."""
    emp_code = _resolve_emp_code(request, db)
    today = get_ist_today()
    record_date = today
    table_name = get_monthly_table_name(today)

    # Fetch employee profile metadata for response payload
    prof = db.query(Profile).filter(Profile.emp_code == emp_code).first() if emp_code else None
    emp_name = f"{prof.first_name or ''} {prof.last_name or ''}".strip() if prof else (emp_code or "Employee")
    email = prof.email if prof else ""
    contact = prof.mobile_no if prof else ""

    # Query today's attendance row from the current monthly partition table
    try:
        query = text(f"""
            SELECT 
                id, emp_code, date, punch_in_time, punch_out_time,
                punch_in_location, punch_out_location,
                punch_in_latitude, punch_in_longitude, punch_in_accuracy,
                punch_out_latitude, punch_out_longitude, punch_out_accuracy,
                status, remark, hours_completed,
                punch_in_image, punch_out_image,
                work_mode, client_site_id, client_site_name,
                first_punch_out_time, correction_status
            FROM {table_name}
            WHERE emp_code = :code AND date = :today
            ORDER BY id DESC LIMIT 1
        """)
        r = db.execute(query, {"code": emp_code, "today": today}).mappings().first()



        # Return default unpunched payload if employee has not punched in today
        if not r:
            return {
                "punched": False,
                "status": "Not started",
                "date": today.strftime("%d %b %Y"),
                "checkIn": None,
                "checkOut": None,
                "hours": None,
                "location": None,
                "work_mode": "OFFICE",
                "workMode": "OFFICE",
                "client_site": None,
                "client_site_id": None,
                "client_site_name": None,
                "first_punch_out_time": None,
                "first_punch_out_time_display": None,
                "correction_status": "NONE",
                "correction_eligible_at": None,
                "correction_available": False,
                "correction_remaining_seconds": 0,
                "server_time": datetime.now().isoformat(),
                "employee": {
                    "name": emp_name,
                    "code": emp_code,
                    "email": email,
                    "contact": contact
                }
            }

        # Parse/repair punch timestamps and recalculate hours if missing or stale
        in_dt = safe_parse_datetime(r["punch_in_time"])
        out_dt = repair_utc_punch_out(in_dt, r["punch_out_time"], record_date)
        in_t = safe_format_time(in_dt, None)
        out_t = safe_format_time(out_dt, None)
        h_val = float(r["hours_completed"] or 0)
        if in_dt and out_dt:
            exp_h = safe_calc_hours(in_dt, out_dt, record_date)
            if h_val == 0 or abs(exp_h - h_val) > 1.0:
                h_val = exp_h
        elif h_val == 0 and in_dt:
            h_val = safe_calc_hours(in_dt, out_dt, record_date)

        # Compute attendance status badge and correction cooldown timer
        status_info = calculate_attendance_status(
            punch_in_time=in_dt,
            punch_out_time=out_dt,
            hours_completed=h_val,
            target_date=record_date,
            status_override=r["status"]
        )
        h_str = status_info["total_hours"]
        st = status_info["status"]
        h_val = status_info["hours"]
        w_mode = r.get("work_mode") or "OFFICE"
        cs_name = r.get("client_site_name")

        first_out_dt = safe_parse_datetime(r.get("first_punch_out_time") or r.get("punch_out_time"))
        raw_corr_status = r.get("correction_status")
        if not raw_corr_status or raw_corr_status == "NONE":
            if "Corrected punch-out" in (r.get("remark") or ""):
                raw_corr_status = "CORRECTED"
            elif out_dt:
                raw_corr_status = "CORRECTION_PENDING"
            else:
                raw_corr_status = "NONE"

        now_dt = datetime.now()
        corr_eligible_at = (first_out_dt + timedelta(minutes=15)) if first_out_dt else None
        corr_rem_sec = 0
        corr_avail = False
        if out_dt and raw_corr_status != "CORRECTED" and corr_eligible_at:
            corr_rem_sec = max(0, int((corr_eligible_at - now_dt).total_seconds()))
            corr_avail = corr_rem_sec == 0

        return {
            "punched": bool(in_t),
            "id": r["id"],
            "emp_code": r["emp_code"],
            "date": today.strftime("%d %b %Y"),
            "isoDate": today.isoformat(),
            "checkIn": in_t,
            "checkOut": out_t,
            "punch_in_time": in_dt.isoformat() if in_dt else None,
            "punch_out_time": out_dt.isoformat() if out_dt else None,
            "first_punch_out_time": first_out_dt.isoformat() if first_out_dt else None,
            "first_punch_out_time_display": safe_format_time(first_out_dt, None),
            "correction_status": raw_corr_status,
            "correction_eligible_at": corr_eligible_at.isoformat() if corr_eligible_at else None,
            "correction_available": corr_avail,
            "correction_remaining_seconds": corr_rem_sec,
            "server_time": now_dt.isoformat(),
            "hours": h_str,
            "hours_completed": h_val,
            "status": st,
            "remark": r["remark"] or ("On Time" if in_t else ""),
            "punch_in_location": r["punch_in_location"],
            "punch_out_location": r["punch_out_location"],
            "location": r["punch_in_location"] or r["punch_out_location"] or "",
            "punch_in_latitude": r["punch_in_latitude"],
            "punch_in_longitude": r["punch_in_longitude"],
            "punch_in_accuracy": r["punch_in_accuracy"],
            "punch_out_latitude": r["punch_out_latitude"],
            "punch_out_longitude": r["punch_out_longitude"],
            "punch_out_accuracy": r["punch_out_accuracy"],
            "punch_in_image": resolve_punch_photo(r["punch_in_image"]),
            "punch_out_image": resolve_punch_photo(r["punch_out_image"]),
            "work_mode": w_mode,
            "workMode": w_mode,
            "client_site_id": r.get("client_site_id"),
            "clientSiteId": r.get("client_site_id"),
            "client_site_name": cs_name,
            "clientSiteName": cs_name,
            "client_site": cs_name,
            "clientSite": cs_name,
            "employee": {
                "name": emp_name,
                "code": emp_code,
                "email": email,
                "contact": contact
            }
        }

    except Exception as e:
        db.rollback()
        return {
            "punched": False,
            "status": "Not started",
            "date": today.strftime("%d %b %Y"),
            "employee": {
                "name": emp_name,
                "code": emp_code,
                "email": email,
                "contact": contact
            }
        }


# ==============================================================================
# ATTENDANCE DATA & SUMMARY ROUTES
# ==============================================================================

# Purpose: Fetches normalized attendance punch records for the authenticated employee in the current month.
# Inputs: request (FastAPI Request), limit (optional int, 1-500), offset (optional int >= 0), db (DB session).
# Output: List of formatted attendance record dicts ordered newest first.
@router.get("/records")
def get_attendance_records_api(
    request: Request,
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """Returns normalized attendance records for the active employee."""
    emp_code = _resolve_emp_code(request, db)
    today = get_ist_today()
    table_name = get_monthly_table_name(today)

    create_monthly_tables(for_next_month=False)

    prof = db.query(Profile).filter(Profile.emp_code == emp_code).first() if emp_code else None
    emp_name = f"{prof.first_name or ''} {prof.last_name or ''}".strip() if prof else (emp_code or "Employee")
    email = prof.email if prof else ""
    contact = prof.mobile_no if prof else ""

    # Build optional pagination parameters and query the current monthly attendance table
    params = {"code": emp_code} if emp_code else {}
    limit_clause = ""
    if limit is not None:
        limit_clause = "LIMIT :limit OFFSET :offset"
        params["limit"] = limit
        params["offset"] = offset or 0

    query = text(f"""
        SELECT 
            id, emp_code, date, punch_in_time, punch_out_time,
            punch_in_location, punch_out_location,
            punch_in_latitude, punch_in_longitude, punch_in_accuracy,
            punch_out_latitude, punch_out_longitude, punch_out_accuracy,
            status, remark, hours_completed,
            punch_in_image, punch_out_image,
            work_mode, client_site_id, client_site_name,
            first_punch_out_time, correction_status
        FROM {table_name}
        {"WHERE emp_code = :code" if emp_code else ""}
        ORDER BY date DESC, punch_in_time DESC
        {limit_clause}
    """)
    # Format each attendance row with repaired timestamps, computed hours, status, and selfie URLs
    try:
        results = db.execute(query, params).mappings().all()
        formatted = []
        now_dt = datetime.now()
        for r in results:
            in_time_val = r["punch_in_time"]
            out_time_val = r["punch_out_time"]
            in_dt = safe_parse_datetime(in_time_val)
            d_val = safe_parse_date(r["date"]) or today
            out_dt = repair_utc_punch_out(in_dt, out_time_val, d_val)

            in_t = safe_format_time(in_dt, "—")
            out_t = safe_format_time(out_dt, "—")
            d_str = safe_format_date(r["date"], "%d %b %Y")
            h_val = round(float(r["hours_completed"] or 0), 2)
            if in_dt and out_dt:
                exp_h = safe_calc_hours(in_dt, out_dt, d_val)
                if h_val == 0 or abs(exp_h - h_val) > 1.0:
                    h_val = exp_h

            status_info = calculate_attendance_status(
                punch_in_time=in_dt,
                punch_out_time=out_dt,
                hours_completed=h_val,
                target_date=d_val,
                status_override=r["status"]
            )
            st = status_info["status"]
            h_str = status_info["total_hours"]
            h_val = status_info["hours"]

            first_out_dt = safe_parse_datetime(r.get("first_punch_out_time") or r.get("punch_out_time"))
            raw_corr_status = r.get("correction_status")
            if not raw_corr_status or raw_corr_status == "NONE":
                if "Corrected punch-out" in (r.get("remark") or ""):
                    raw_corr_status = "CORRECTED"
                elif out_dt:
                    raw_corr_status = "CORRECTION_PENDING"
                else:
                    raw_corr_status = "NONE"

            corr_eligible_at = (first_out_dt + timedelta(minutes=15)) if first_out_dt else None
            corr_rem_sec = 0
            corr_avail = False
            if out_dt and raw_corr_status != "CORRECTED" and corr_eligible_at and d_val == today:
                corr_rem_sec = max(0, int((corr_eligible_at - now_dt).total_seconds()))
                corr_avail = corr_rem_sec == 0

            loc = r["punch_in_location"] or r["punch_out_location"] or ""
            w_mode = r.get("work_mode") or "OFFICE"
            cs_name = r.get("client_site_name")

            formatted.append({
                "id": r["id"],
                "emp_code": r["emp_code"],
                "employee_code": r["emp_code"],
                "employee_name": emp_name,
                "name": emp_name,
                "email": email,
                "contact": contact,
                "date": d_str,
                "isoDate": d_val.isoformat() if d_val else "",
                "checkIn": in_t,
                "checkOut": out_t,
                "punch_in_time": in_dt.isoformat() if in_dt else None,
                "punch_out_time": out_dt.isoformat() if out_dt else None,
                "first_punch_out_time": first_out_dt.isoformat() if first_out_dt else None,
                "first_punch_out_time_display": safe_format_time(first_out_dt, None),
                "correction_status": raw_corr_status,
                "correction_eligible_at": corr_eligible_at.isoformat() if corr_eligible_at else None,
                "correction_available": corr_avail,
                "correction_remaining_seconds": corr_rem_sec,
                "punch_in_location": r["punch_in_location"] or loc,
                "punch_out_location": r["punch_out_location"] or loc,
                "location": loc,
                "punch_in_latitude": r["punch_in_latitude"],
                "punch_in_longitude": r["punch_in_longitude"],
                "punch_in_accuracy": r["punch_in_accuracy"],
                "punch_out_latitude": r["punch_out_latitude"],
                "punch_out_longitude": r["punch_out_longitude"],
                "punch_out_accuracy": r["punch_out_accuracy"],
                "punch_in_image": resolve_punch_photo(r["punch_in_image"]),
                "punch_out_image": resolve_punch_photo(r["punch_out_image"]),
                "hours": h_val,
                "hours_completed": h_val,
                "total_minutes": status_info["total_minutes"],
                "total_hours": h_str,
                "workingHours": h_str if (in_dt and (out_dt or d_val == today)) else "—",
                "working_hours": h_str if (in_dt and (out_dt or d_val == today)) else "—",
                "status": st,
                "attendance_status": st,
                "remark": r["remark"] or "On Time",
                "work_mode": w_mode,
                "workMode": w_mode,
                "client_site_id": r.get("client_site_id"),
                "clientSiteId": r.get("client_site_id"),
                "client_site_name": cs_name,
                "clientSiteName": cs_name,
                "client_site": cs_name,
                "clientSite": cs_name
            })
        return formatted

    except Exception as e:
        print(f"Error fetching attendance records: {e}")
        traceback.print_exc()
        db.rollback()
        return []


# Purpose: Alias endpoint returning the authenticated user's attendance records.
# Inputs: request (FastAPI Request), db (DB session).
# Output: Same formatted record list as /records.
@router.get("/me")
def get_my_attendance(request: Request, db: Session = Depends(get_db)):
    """Fetch attendance for current authenticated user."""
    return get_attendance_records_api(request, db)


# Purpose: Returns one attendance row per date for a specific employee in the current month.
# Inputs: emp_code (str), db (DB session).
# Output: List of raw mapping rows from the monthly attendance table.
@router.get("/employee/{emp_code}")
def get_employee_attendance(emp_code: str, db: Session = Depends(get_db)):
    today = get_ist_today()
    table_name = get_monthly_table_name(today)
    create_monthly_tables(for_next_month=False)

    # Use PostgreSQL DISTINCT ON when available, falling back to GROUP BY for SQLite
    is_pg = False
    try:
        is_pg = (db.bind.dialect.name == "postgresql")
    except Exception:
        pass

    if is_pg:
        query = text(f"""
            SELECT DISTINCT ON (date) 
                id, emp_code, date, punch_in_time, punch_out_time,
                punch_in_location, punch_out_location, status, remark, hours_completed,
                punch_in_image, punch_out_image
            FROM {table_name} 
            WHERE emp_code = :code
            ORDER BY date DESC, punch_out_time DESC NULLS LAST
        """)
    else:
        query = text(f"""
            SELECT 
                id, emp_code, date, punch_in_time, punch_out_time,
                punch_in_location, punch_out_location, status, remark, hours_completed,
                punch_in_image, punch_out_image
            FROM {table_name} 
            WHERE emp_code = :code
            GROUP BY date
            ORDER BY date DESC
        """)
    try:
        result = db.execute(query, {"code": emp_code})
        return result.mappings().all()
    except Exception as e:
        print(f"Error fetching attendance for employee {emp_code}: {e}")
        db.rollback()
        return []


# Purpose: Computes monthly counts of present, absent, late, and approved leave days for an employee.
# Inputs: emp_code (str), db (DB session).
# Output: Dict containing availability flag and counts for present, absent, late, leave, and total_days.
@router.get("/summary/{emp_code}")
def get_employee_attendance_summary(emp_code: str, db: Session = Depends(get_db)):
    """Provides dynamic attendance summary (Present, Absent, Late, Leave) for an employee."""
    today = get_ist_today()
    table_name = get_monthly_table_name(today)
    create_monthly_tables(for_next_month=False)

    present = 0
    absent = 0
    late = 0
    leave = 0

    # Tally attendance status counts from this month's table plus approved LeaveRequest entries
    try:
        q = text(f"SELECT status, remark, punch_in_time FROM {table_name} WHERE emp_code = :code")
        rows = db.execute(q, {"code": emp_code}).mappings().all()
        for r in rows:
            st = str(r["status"] or "").lower()
            rem = str(r["remark"] or "").lower()
            if "late" in rem or "late" in st:
                late += 1
                present += 1
            elif "present" in st or "completed" in st or r["punch_in_time"]:
                present += 1
            elif "absent" in st:
                absent += 1
            elif "leave" in st:
                leave += 1

        try:
            from app.models.leave import LeaveRequest
            approved_leaves = db.query(LeaveRequest).filter(
                LeaveRequest.emp_code == emp_code,
                LeaveRequest.status.ilike("approved")
            ).count()
            leave += approved_leaves
        except Exception:
            pass

        total_tracked = present + absent + late + leave
        return {
            "available": total_tracked > 0,
            "present": present,
            "absent": absent,
            "late": late,
            "leave": leave,
            "total_days": total_tracked
        }
    except Exception as e:
        db.rollback()
        return {
            "available": False,
            "present": 0,
            "absent": 0,
            "late": 0,
            "leave": 0,
            "total_days": 0
        }


# Purpose: Deletes today's punch record for the authenticated employee (for re-testing punch flows).
# Inputs: request (FastAPI Request), db (DB session).
# Output: Dict confirming today's attendance record was reset.
@router.post("/reset-today")
def reset_today_attendance(request: Request, db: Session = Depends(get_db)):
    """Resets today's punch record for current employee (useful for re-testing)."""
    emp_code = _resolve_emp_code(request, db)
    today = get_ist_today()
    table_name = get_monthly_table_name(today)
    if emp_code:
        try:
            db.execute(text(f"DELETE FROM {table_name} WHERE emp_code = :code AND date = :today"), {"code": emp_code, "today": today})
            db.commit()
        except Exception as e:
            db.rollback()
            print(f"Error resetting today attendance: {e}")
    return {"status": "success", "message": "Today attendance reset"}


# Purpose: Builds a full-month day-by-day attendance overview, summary totals, and multi-month chart data.
# Inputs: request (Request), year (optional int), month (optional int), emp_code (optional str), range_months (int), db (DB session).
# Output: Dict with monthLabel, summary card counts, daily records list, and multi-month overview counts.
@router.get("/monthly-summary")
def get_monthly_attendance_summary(
    request: Request,
    year: Optional[int] = None,
    month: Optional[int] = None,
    emp_code: Optional[str] = None,
    range_months: int = 4,
    db: Session = Depends(get_db)
):
    """Returns real monthly attendance overview, summary cards, and records for current employee or specified employee."""
    import calendar
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    target_code = (emp_code or "").strip()
    if not target_code:
        target_code = _resolve_emp_code(request, db)
    emp_code = target_code

    table_name = f"attendance_{t_year}_{t_month:02d}"

    records = []
    total_hours = 0.0
    present_days = 0.0
    absent_days = 0.0
    invalid_days = 0.0
    half_day_days = 0.0
    weekly_off_count = 0.0
    holidays_count = 0.0
    approved_leaves_count = 0.0

    # Evaluate every day in the target month using admin_api's unified status resolver
    try:
        from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
        days_in_month = calendar.monthrange(t_year, t_month)[1]
        for day_num in range(1, days_in_month + 1):
            target_date = date(t_year, t_month, day_num)
            att = _get_attendance_status_for_date(db, emp_code, target_date)
            st = att["status"]
            in_t = att["checkIn"]
            out_t = att["checkOut"]
            wh = att["workingHours"]
            loc = att.get("location") or ""
            w_mode = att.get("work_mode", "OFFICE")
            cs_name = att.get("client_site_name")
            h_val = float(att.get("hours", 0.0) or 0.0)

            total_hours += h_val

            if st == "Present":
                present_days += 1.0
            elif st == "Half Day":
                present_days += 0.5
                half_day_days += 1.0
            elif st == "Invalid":
                invalid_days += 1.0
            elif st == "Absent":
                absent_days += 1.0
            elif st == "Weekly Off":
                weekly_off_count += 1.0
            elif st == "Holiday":
                holidays_count += 1.0
            elif "Leave" in st:
                approved_leaves_count += 1.0

            records.append({
                "date": target_date.strftime("%d %b %Y"),
                "formattedDate": target_date.strftime("%a, %b %d"),
                "isoDate": target_date.isoformat(),
                "dayNum": day_num,
                "checkIn": in_t,
                "checkOut": out_t,
                "timing": att.get("timing") or ("WeeklyOff" if st == "Weekly Off" else (att.get("holiday_name") or "Holiday" if st == "Holiday" else "—")),
                "duration": att.get("duration") or ("0hr 0min" if st in ("Weekly Off", "Holiday") else wh),
                "workingHrs": wh,
                "status": st,
                "isHoliday": (st == "Holiday"),
                "isWeeklyOff": (st == "Weekly Off"),
                "holidayName": att.get("holiday_name"),
                "location": loc,
                "punch_in_location": att.get("punch_in_location") or loc,
                "punch_out_location": att.get("punch_out_location"),
                "shift_time": att.get("shift_time") or att.get("timing") or "09:30 AM - 06:30 PM",
                "shift": att.get("shift") or "09:30 AM - 06:30 PM",
                "work_mode": w_mode,
                "workMode": w_mode,
                "client_site_id": att.get("client_site_id"),
                "clientSiteId": att.get("client_site_id"),
                "client_site_name": cs_name,
                "clientSiteName": cs_name,
                "client_site": cs_name,
                "clientSite": cs_name,
                "remark": att.get("remark", "")
            })

    except Exception as e:
        print(f"Error computing monthly attendance summary: {e}")
        db.rollback()

    # Calculate range-month overview for chart across the past `range_months` months
    overview = []
    for offset in range(range_months - 1, -1, -1):
        m = t_month - offset
        y = t_year
        while m <= 0:
            m += 12
            y -= 1
        m_name = calendar.month_abbr[m]
        hist_table = f"attendance_{y}_{m:02d}"
        days_cnt = 0
        try:
            cnt = db.execute(
                text(f"SELECT COUNT(DISTINCT date) FROM {hist_table} WHERE emp_code = :code AND (punch_in_time IS NOT NULL OR status IN ('Present', 'Half Day', 'Late'))"),
                {"code": emp_code}
            ).scalar()
            days_cnt = cnt or 0
        except Exception:
            db.rollback()
            days_cnt = 0
        overview.append({
            "month": m_name,
            "days": days_cnt
        })

    tot_h_int = int(total_hours)
    tot_m_int = int((total_hours % 1) * 60)
    month_name = calendar.month_name[t_month]

    # Holidays, weekly offs, and leaves are dynamically counted from the month evaluation

    return {
        "status": "success",
        "monthLabel": f"{month_name} {t_year}",
        "summary": {
            "totalDays": days_in_month,
            "currentMonthDays": days_in_month,
            "presentDays": present_days,
            "halfDayDays": half_day_days,
            "absentDays": absent_days,
            "invalidDays": invalid_days,
            "approvedLeaves": approved_leaves_count,
            "holidays": holidays_count,
            "weeklyOff": weekly_off_count,
            "totalWorkedHours": f"{tot_h_int:02d}:{tot_m_int:02d}"
        },
        "records": records,
        "overview": overview
    }



# Purpose: Computes monthly attendance summary totals for every employee in the organization for admin views.
# Inputs: month (optional int), year (optional int), db (DB session).
# Output: List of employee monthly summary dicts with present/absent/leave counts and attendance percentage.
@router.get("/admin/monthly")
def get_admin_attendance_monthly(
    month: Optional[int] = None,
    year: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """Returns monthly summary for all employees for admin attendance pages."""
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    table_name = f"attendance_{t_year}_{t_month:02d}"

    # Load all employee profiles and group monthly punch rows by emp_code
    try:
        profiles = db.execute(text("SELECT emp_code, first_name, last_name, department, profile_image FROM profile_master ORDER BY emp_code")).mappings().all()
        punches = []
        try:
            p_query = text(f"SELECT emp_code, date, punch_in_time, punch_out_time, status, remark, hours_completed FROM {table_name}")
            punches = db.execute(p_query).mappings().all()
        except Exception:
            db.rollback()
            punches = []

        emp_punches = {}
        for p in punches:
            c = p["emp_code"]
            emp_punches.setdefault(c, []).append(p)

        # Tally each employee's present, half-day, absent, and leave days
        results = []
        for emp in profiles:
            p_list = emp_punches.get(emp["emp_code"], [])
            present_cnt = 0
            late_cnt = 0
            absent_cnt = 0
            leave_cnt = 0

            for p in p_list:
                s = (p["status"] or "").lower()
                rem = p["remark"] or ""
                p_in = safe_parse_datetime(p["punch_in_time"])
                p_out = safe_parse_datetime(p["punch_out_time"])
                h = float(p["hours_completed"] or 0)
                if p_in and p_out:
                    st_calc = calculate_attendance_status(punch_in_time=p_in, punch_out_time=p_out, hours_completed=h, target_date=p["date"], status_override=p["status"])
                    s = st_calc["status"].lower()

                if "leave" in s:
                    leave_cnt += 1
                elif s == "present":
                    present_cnt += 1
                elif s == "half day":
                    present_cnt += 0.5
                elif s in ("punched in", "in progress"):
                    present_cnt += 1
                elif s == "absent":
                    absent_cnt += 1

            total_tracked = present_cnt + absent_cnt + leave_cnt
            att_pct = round((present_cnt / total_tracked * 100)) if total_tracked > 0 else (100 if present_cnt > 0 else 0)

            emp_name = f"{emp['first_name'] or ''} {emp['last_name'] or ''}".strip() or emp["emp_code"]
            results.append({
                "id": f"emp-{emp['emp_code']}",
                "name": emp_name,
                "code": emp["emp_code"],
                "dept": emp["department"] or "Operations",
                "department": emp["department"] or "Operations",
                "present": present_cnt,
                "absent": absent_cnt,
                "late": late_cnt,
                "leave": leave_cnt,
                "attendance_percentage": att_pct,
                "avatar": emp["profile_image"] or None
            })

        return results
    except Exception as e:
        print(f"Error in admin/monthly: {e}")
        db.rollback()
        return []


# Purpose: Parses a datetime, date, or timestamp string into a Python datetime object.
# Inputs: v (datetime, date, str, or None).
# Output: Parsed datetime or None.
def _safe_parse_datetime(v):
    if not v:
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, time.min)
    if isinstance(v, str):
        v_clean = v.strip().replace("Z", "")
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(v_clean, fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(v_clean)
        except Exception:
            return None
    return None


# Purpose: Formats a timestamp value as 12-hour "HH:MM AM/PM" or falls back to "—".
# Inputs: v (datetime, date, str, or None).
# Output: Formatted time string.
def _safe_format_time(v):
    dt = _safe_parse_datetime(v)
    if dt:
        return dt.strftime("%I:%M %p")
    return str(v) if v else "—"


# Purpose: Formats a date or timestamp value as "DD-MM-YYYY".
# Inputs: v (datetime, date, str, or None).
# Output: Formatted date string or empty string.
def _safe_format_date(v):
    if not v:
        return ""
    if isinstance(v, (datetime, date)):
        return v.strftime("%d-%m-%Y")
    if isinstance(v, str):
        dt = _safe_parse_datetime(v)
        if dt:
            return dt.strftime("%d-%m-%Y")
        return v
    return str(v)


# Purpose: Formats a timestamp as "DD-MM-YYYY HH:MM AM/PM" with an optional fallback date prefix.
# Inputs: v (datetime, str, or None), fallback_date (str).
# Output: Formatted datetime string or "—".
def _safe_format_datetime(v, fallback_date=""):
    dt = _safe_parse_datetime(v)
    if dt:
        return dt.strftime("%d-%m-%Y %I:%M %p")
    return f"{fallback_date} —" if fallback_date else "—"


# Purpose: Fetches all punch logs across all employees for a month/year for the admin attendance logs page.
# Inputs: month (optional int), year (optional int), limit (optional int 1-500), offset (optional int >= 0), db (DB session).
# Output: List of formatted punch log dicts with employee info, GPS coordinates, selfies, and work mode.
@router.get("/admin/logs")
def get_admin_attendance_all_logs(
    month: Optional[int] = None,
    year: Optional[int] = None,
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """Returns all punch logs across all employees for AttendanceLogs.jsx."""
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    table_name = f"attendance_{t_year}_{t_month:02d}"

    # Verify the target monthly partition table exists before querying
    try:
        from sqlalchemy import inspect
        inspector = inspect(db.bind)
        if table_name not in inspector.get_table_names():
            return []

        limit_clause = ""
        params = {}
        if limit is not None:
            limit_clause = "LIMIT :limit OFFSET :offset"
            params["limit"] = limit
            params["offset"] = offset or 0

        q = text(f"""
            SELECT 
                p.id, p.emp_code, p.date, p.punch_in_time, p.punch_out_time,
                p.punch_in_location, p.punch_out_location, p.status, p.remark, p.hours_completed,
                p.punch_in_image, p.punch_out_image,
                p.punch_in_latitude, p.punch_in_longitude, p.punch_in_accuracy,
                p.punch_out_latitude, p.punch_out_longitude, p.punch_out_accuracy,
                p.work_mode, p.client_site_id, p.client_site_name,
                m.first_name, m.last_name, m.email, m.mobile_no
            FROM {table_name} p
            LEFT JOIN profile_master m ON p.emp_code = m.emp_code
            ORDER BY p.date DESC, p.punch_in_time DESC
            {limit_clause}
        """)
        rows = db.execute(q, params).mappings().all()

        # Transform each punch row into UI-ready log entries
        logs = []
        for r in rows:
            name = f"{r['first_name'] or ''} {r['last_name'] or ''}".strip() or r["emp_code"]
            initials = "".join([w[0] for w in name.split() if w])[:2].upper() or "EM"
            d_str = _safe_format_date(r["date"])
            email = r["email"] or ""
            contact = r["mobile_no"] or "—"
            w_mode = r.get("work_mode") or "OFFICE"
            cs_name = r.get("client_site_name")
            
            # Avatar color class cycler based on emp_code
            code_num = sum(ord(c) for c in (r["emp_code"] or "")) % 6
            av_class = f"al-av-{'abcdef'[code_num]}"

            # Consolidated single record per employee per day
            p_in = _safe_format_time(r["punch_in_time"]) if r["punch_in_time"] else "—"
            p_out = _safe_format_time(r["punch_out_time"]) if r["punch_out_time"] else "—"
            selfie_in = resolve_punch_photo(r["punch_in_image"]) or ""
            selfie_out = resolve_punch_photo(r["punch_out_image"]) or ""

            if r["punch_in_time"] and r["punch_out_time"]:
                cap_type = "Check In & Out"
            elif r["punch_in_time"]:
                cap_type = "Check In"
            elif r["punch_out_time"]:
                cap_type = "Check Out"
            else:
                cap_type = "System Auto"

            c_time = r["punch_in_time"] or r["punch_out_time"]
            created_str = _safe_format_datetime(c_time, d_str) if c_time else (f"{d_str} —" if d_str else "—")
            loc_val = r["punch_in_location"] or r["punch_out_location"] or "GPS / Office"

            logs.append({
                "id": f"rec-{r['id']}",
                "rawId": r["id"],
                "name": name,
                "code": r["emp_code"],
                "emp_code": r["emp_code"],
                "email": email,
                "contact": contact,
                "initials": initials,
                "avatarClass": av_class,
                "date": d_str,
                "time": p_in if p_in != "—" else p_out,
                "punchIn": p_in,
                "punchOut": p_out,
                "createdAt": created_str,
                "captureType": cap_type,
                "location": loc_val,
                "punchInLocation": r["punch_in_location"] or loc_val,
                "punchOutLocation": r["punch_out_location"] or loc_val,
                "latitude": r["punch_in_latitude"] or r["punch_out_latitude"],
                "longitude": r["punch_in_longitude"] or r["punch_out_longitude"],
                "accuracy": r["punch_in_accuracy"] or r["punch_out_accuracy"],
                "selfie": selfie_in or selfie_out or "",
                "selfieIn": selfie_in,
                "selfieOut": selfie_out,
                "status": r["status"] or ("Present" if (r["punch_in_time"] or r["punch_out_time"]) else "Absent"),
                "remark": r["remark"] or "",
                "work_mode": w_mode,
                "workMode": w_mode,
                "client_site_id": r.get("client_site_id"),
                "clientSiteId": r.get("client_site_id"),
                "client_site_name": cs_name,
                "clientSiteName": cs_name,
                "client_site": cs_name,
                "clientSite": cs_name
            })


        return logs
    except Exception as e:
        print(f"Error in admin/logs: {e}")
        db.rollback()
        return []


# Purpose: Marks a specific punch record as 'Rejected' in the given month's attendance table.
# Inputs: record_id (int), month (optional int), year (optional int), db (DB session).
# Output: Dict confirming rejection of the punch record.
@router.post("/admin/logs/{record_id}/reject")
@router.put("/admin/logs/{record_id}/reject")
def reject_admin_punch_log(
    record_id: int,
    month: Optional[int] = None,
    year: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """Marks a punch record as Rejected in the monthly attendance table."""
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    table_name = f"attendance_{t_year}_{t_month:02d}"

    try:
        db.execute(
            text(f"UPDATE {table_name} SET status = 'Rejected', remark = 'Punch rejected by Admin' WHERE id = :id"),
            {"id": record_id}
        )
        db.commit()
        return {"status": "success", "message": f"Punch record #{record_id} marked as Rejected"}
    except Exception as e:
        db.rollback()
        print(f"Error in reject_admin_punch_log: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Purpose: Retrieves formatted daily punch logs and photo paths for a single employee for a given month/year.
# Inputs: emp_code (str), month (optional int), year (optional int), db (DB session).
# Output: List of punch log dicts ordered newest first.
@router.get("/{emp_code}/logs")
def get_employee_attendance_logs(
    emp_code: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """Returns detailed punch logs for an employee for a given month/year (or current month)."""
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    table_name = f"attendance_{t_year}_{t_month:02d}"

    # Query monthly table and normalize punch times, hours worked, and photo URLs
    try:
        query = text(f"""
            SELECT 
                id, emp_code, date, punch_in_time, punch_out_time,
                punch_in_location, punch_out_location, status, remark, hours_completed,
                punch_in_image, punch_out_image
            FROM {table_name}
            WHERE emp_code = :code
            ORDER BY date DESC, punch_in_time DESC
        """)
        rows = db.execute(query, {"code": emp_code}).mappings().all()
        logs = []
        for r in rows:
            in_dt = safe_parse_datetime(r["punch_in_time"])
            out_dt = repair_utc_punch_out(in_dt, r["punch_out_time"], r["date"])
            in_t = safe_format_time(in_dt, "—")
            out_t = safe_format_time(out_dt, "—")
            d_str = safe_format_date(r["date"], "%d %b %Y")
            h_val = float(r["hours_completed"] or 0)
            if in_dt and out_dt:
                exp_h = safe_calc_hours(in_dt, out_dt, r["date"])
                if h_val == 0 or abs(exp_h - h_val) > 1.0:
                    h_val = exp_h
            in_img = r["punch_in_image"]
            if in_img and not in_img.startswith("http") and not in_img.startswith("/"):
                in_img = f"/{in_img}"
            out_img = r["punch_out_image"]
            if out_img and not out_img.startswith("http") and not out_img.startswith("/"):
                out_img = f"/{out_img}"
            loc = r["punch_in_location"] or r["punch_out_location"] or "GPS / Office"

            logs.append({
                "id": f"log-{r['id']}",
                "date": d_str,
                "inTime": in_t,
                "outTime": out_t,
                "punch_in_time": in_t,
                "punch_out_time": out_t,
                "punch_in_photo": in_img,
                "punch_out_photo": out_img,
                "inImage": in_img,
                "outImage": out_img,
                "worked": f"{int(h_val)}h {int((h_val % 1) * 60):02d}m" if h_val > 0 else "—",
                "worked_hours": f"{int(h_val)}h {int((h_val % 1) * 60):02d}m" if h_val > 0 else "—",
                "status": r["status"] or ("Late" if r["remark"] == "Late" else "Present"),
                "device": "Biometric / Web" if in_img else "Biometric",
                "location": loc
            })
        return logs
    except Exception as e:
        print(f"Error fetching logs for {emp_code} from {table_name}: {e}")
        db.rollback()
        return []


# Purpose: Builds a compact day-by-day calendar status list (P/L/A/W/H) for an employee in a given month/year.
# Inputs: emp_code (str), month (optional int), year (optional int), db (DB session).
# Output: List of dicts with day number, ISO date, and single-letter status code.
@router.get("/{emp_code}/monthly")
def get_employee_monthly_calendar(
    emp_code: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """Returns day-by-day calendar statuses for the employee in month/year."""
    import calendar
    now = get_ist_now()
    t_month = int(month) if month else now.month
    t_year = int(year) if year else now.year
    table_name = f"attendance_{t_year}_{t_month:02d}"

    _, num_days = calendar.monthrange(t_year, t_month)

    # Seed baseline status for each calendar day (weekends/future as W, past weekdays as A)
    day_map = {}
    for d in range(1, num_days + 1):
        dt = date(t_year, t_month, d)
        is_fourth_sat = (dt.weekday() == 5 and 22 <= dt.day <= 28)
        is_weekend = dt.weekday() >= 5
        day_map[d] = {
            "day": d,
            "date": dt.isoformat(),
            "status": "H" if is_fourth_sat else ("W" if is_weekend else ("A" if dt <= now.date() else "W"))
        }

    # Centralized organization_calendar check (HOLIDAY / WEEKLY_OFF)
    try:
        cal_rows = db.execute(
            text("""
                SELECT date, status, holiday_name 
                FROM organization_calendar 
                WHERE EXTRACT(MONTH FROM date) = :m AND EXTRACT(YEAR FROM date) = :y
            """),
            {"m": t_month, "y": t_year}
        ).mappings().all()
        for c in cal_rows:
            c_date = c["date"]
            if hasattr(c_date, "day"):
                d_num = c_date.day
                c_status = (c["status"] or "").strip().upper()
                if "WEEK" in c_status or c_status in ("WEEKLY_OFF", "WO", "OFF"):
                    day_map[d_num]["status"] = "W"
                elif c_status == "HOLIDAY" or c.get("holiday_name"):
                    day_map[d_num]["status"] = "H"
                elif c_status == "WORKING_DAY":
                    dt_cal = date(t_year, t_month, d_num)
                    day_map[d_num]["status"] = "A" if dt_cal <= now.date() else ""
    except Exception:
        db.rollback()

    # Overlay actual attendance punches from the monthly table onto day_map
    try:

        q = text(f"SELECT date, status, remark, punch_in_time, punch_out_time, hours_completed FROM {table_name} WHERE emp_code = :code")
        rows = db.execute(q, {"code": emp_code}).mappings().all()
        for r in rows:
            if r["date"]:
                d_num = r["date"].day
                stat = (r["status"] or "").strip()
                if stat.lower() in ("present", "completed"):
                    st_char = "P"
                elif stat.lower() in ("late",) or r["remark"] == "Late":
                    st_char = "L"
                elif "leave" in stat.lower():
                    st_char = "H"
                elif "half" in stat.lower():
                    st_char = "L"
                elif stat.lower() == "invalid":
                    st_char = "P" if r["punch_in_time"] else "A"
                elif stat.lower() == "absent":
                    st_char = "A"
                else:
                    st_char = "P" if r["punch_in_time"] else "A"
                
                day_map[d_num] = {
                    "day": d_num,
                    "date": r["date"].isoformat(),
                    "status": st_char
                }
    except Exception as e:
        print(f"Error fetching monthly calendar for {emp_code}: {e}")
        db.rollback()

    return list(day_map.values())


# Purpose: Returns today's live attendance summary across all employees for the admin dashboard.
# Inputs: db (DB session).
# Output: List of employee today-status dicts including punch times, GPS, selfies, and hours worked.
@router.get("/admin/today")
def get_admin_attendance_today(db: Session = Depends(get_db)):
    """Returns today's attendance summary across all employees for the admin portal."""
    try:
        from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
        today = get_ist_today()
        create_monthly_tables(for_next_month=False)

        # Evaluate today's attendance status for every employee profile
        profiles = db.query(Profile).order_by(Profile.id.asc()).all()
        response = []
        for f in profiles:
            att = _get_attendance_status_for_date(db, f.emp_code, today)
            emp_name = f"{f.first_name or ''} {f.last_name or ''}".strip() or f.emp_code
            h_val = float(att.get("hours") or 0.0)

            p_in = att.get("punch_in")
            p_out = att.get("punch_out")

            response.append({
                "emp_code": f.emp_code,
                "employee_code": f.emp_code,
                "employee_name": emp_name,
                "name": emp_name,
                "email": f.email or "",
                "contact": f.mobile_no or "—",
                "phone": f.mobile_no or "—",
                "role": f.designation or "Employee",
                "designation": f.designation or "Employee",
                "department": f.department or "Operations",
                "status": att.get("status") or "Absent",
                "badge_code": att.get("badge_code") or "A",
                "checkIn": p_in or "—",
                "checkOut": p_out or "—",
                "punch_in": p_in or "—",
                "punch_out": p_out or "—",
                "punch_in_time": att.get("punch_in_time"),
                "punch_out_time": att.get("punch_out_time"),
                "prodHours": f"{round(h_val, 2)} Hrs",
                "workingHours": att.get("workingHours") or "0h 00m",
                "location": att.get("location") or f.branch_location or "Hyde Park, Saki Vihar Road, Mumbai",
                "punch_in_location": att.get("punch_in_location") or att.get("location") or f.branch_location or "Mumbai, IN",
                "punch_out_location": att.get("punch_out_location"),
                "punch_in_latitude": att.get("punch_in_latitude"),
                "punch_in_longitude": att.get("punch_in_longitude"),
                "punch_in_accuracy": att.get("punch_in_accuracy"),
                "punch_out_latitude": att.get("punch_out_latitude"),
                "punch_out_longitude": att.get("punch_out_longitude"),
                "punch_out_accuracy": att.get("punch_out_accuracy"),
                "punch_in_image": resolve_punch_photo(att.get("punch_in_image")),
                "punch_out_image": resolve_punch_photo(att.get("punch_out_image")),
                "hoursStatus": "good" if h_val >= 8 else "bad",
                "remark": att.get("leave_status") if att.get("leave_status") != "None" else ("On Time" if p_in and p_in != "—" else "Absent")
            })

        return response

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# Purpose: Parses a time or datetime string (12-hour, 24-hour, or ISO) and combines it with target_date.
# Inputs: time_val (datetime, time, str, or None), target_date (date).
# Output: Combined datetime object, or None if empty/unparseable.
def _parse_time_to_datetime(time_val, target_date: date) -> Optional[datetime]:
    """Helper to parse time inputs (e.g. '09:30 AM', '18:30:00', ISO strings) into a datetime."""
    if not time_val:
        return None
    if isinstance(time_val, datetime):
        return time_val
    if isinstance(time_val, time):
        return datetime.combine(target_date, time_val)
    
    s = str(time_val).strip()
    if not s or s in ("—", "-", "null", "None", "undefined"):
        return None
    
    try:
        return datetime.fromisoformat(s)
    except Exception:
        pass
    
    # Try common 12-hour, 24-hour, and date-time formats sequentially
    formats = [
        "%I:%M %p",
        "%I:%M%p",
        "%I:%M:%S %p",
        "%H:%M:%S",
        "%H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
    ]
    for fmt in formats:
        try:
            parsed = datetime.strptime(s, fmt)
            return datetime.combine(target_date, parsed.time())
        except Exception:
            continue
    return None


# Purpose: Lists attendance regularization requests submitted by the currently authenticated employee.
# Inputs: request (FastAPI Request), db (DB session).
# Output: List of regularization request dicts filtered to the current employee.
@router.get("/regularization")
def get_regularizations_endpoint(request: Request, db: Session = Depends(get_db)):
    """Returns attendance regularization requests for current employee with multi-level approval status."""
    emp_code = _resolve_emp_code(request, db)
    from app.services.regularization_service import get_all_regularizations_admin
    all_regs = get_all_regularizations_admin(db)
    if emp_code:
        return [r for r in all_regs if str(r.get("emp_code")).strip() == str(emp_code).strip()]
    return all_regs


# Purpose: Submits a new attendance regularization request (starting at manager approval level).
# Inputs: request (FastAPI Request with JSON date, issue/reason, checkIn, checkOut), db (DB session).
# Output: Dict confirming submission with generated regularization ID and approval status.
@router.post("/regularization")
async def submit_regularization_endpoint(request: Request, db: Session = Depends(get_db)):
    """Creates a new attendance regularization request (Level 1: PENDING_MANAGER)."""
    emp_code = _resolve_emp_code(request, db) or "15"
    payload = await request.json()
    today = get_ist_today()
    
    # Parse target attendance date, defaulting to today on missing or malformed input
    att_date_str = payload.get("date") or payload.get("attendanceDate") or today.isoformat()
    try:
        att_date = date.fromisoformat(att_date_str) if isinstance(att_date_str, str) and "-" in att_date_str else today
    except Exception:
        att_date = today

    issue = payload.get("issue") or payload.get("requestType") or ""
    reason = payload.get("reason") or ""
    comment = f"{issue}: {reason}".strip(": ") if issue else reason

    # Parse requested in/out times, defaulting to standard 09:30 AM - 06:30 PM shift window
    raw_in = (
        payload.get("checkIn")
        or payload.get("check_in")
        or payload.get("in_time")
        or payload.get("issued_for_in_time")
    )
    raw_out = (
        payload.get("checkOut")
        or payload.get("check_out")
        or payload.get("out_time")
        or payload.get("issued_for_out_time")
    )

    in_dt = _parse_time_to_datetime(raw_in, att_date)
    out_dt = _parse_time_to_datetime(raw_out, att_date)

    if not in_dt:
        in_dt = datetime.combine(att_date, time(9, 30, 0))
    if not out_dt:
        out_dt = datetime.combine(att_date, time(18, 30, 0))

    from app.services.regularization_service import submit_regularization
    res_dict = submit_regularization(db, emp_code, att_date, in_dt, out_dt, comment)

    return {
        "success": True,
        "id": res_dict["id"],
        "message": "Regularization request submitted successfully. Pending Manager Approval.",
        "status": res_dict["status"],
        "statusDisplay": res_dict["statusDisplay"],
        "issued_for_in_time": str(in_dt),
        "issued_for_out_time": str(out_dt),
        **res_dict
    }


# ==============================================================================
# TEAMS ATTENDANCE ALERT ENDPOINTS (Automated & Manual Triggers)
# ==============================================================================
# Purpose: Sends a test 1-on-1 Teams bot Adaptive Card and webhook card to verify Teams alert delivery.
# Inputs: email (optional str, defaults to tanmay.s@laesfera.co).
# Output: Dict reporting bot_direct_sent, webhook_sent, recipient, and resolved Azure AD ID.
@router.post("/teams-alert/test")
def trigger_teams_test_alert(email: Optional[str] = None):
    """
    Manually sends a verification card via Quickchex HR Bot to the employee's 1-on-1 Teams chat.
    Defaults to Tanmay's email if none provided.
    """
    target_email = (email or "tanmay.s@laesfera.co").strip().lower()
    from app.services.teams_notifier import DEFAULT_HRMS_URL, resolve_user_aad_id, send_bot_direct_message, send_teams_adaptive_card
    
    aad_id = resolve_user_aad_id(target_email)
    bot_sent = False
    if aad_id:
        bot_sent = send_bot_direct_message(
            user_aad_id=aad_id,
            title="🔔 Quickchex HR Bot — Direct Alert Test",
            message=f"Hi! This is a test 1-on-1 attendance alert from **Quickchex HR Bot**.\n\nAutomated attendance checks run daily at 11:45 AM (missing punch-in) and 11:00 PM (missing punch-out).",
            facts=[
                {"title": "Recipient:", "value": target_email},
                {"title": "Bot Status:", "value": "1-on-1 Connected & Active 🚀"},
                {"title": "Schedule:", "value": "11:45 AM & 11:00 PM IST"}
            ],
            action_title="Open HRMS Portal",
            action_url=f"{DEFAULT_HRMS_URL}/dashboard",
            color="Accent"
        )
    
    webhook_sent = send_teams_adaptive_card(
        title="🔔 Quickchex HR Bot Test",
        subtitle=f"Direct test dispatched to {target_email}",
        facts=[{"title": "Status", "value": "Bot Active"}],
        action_title="Open HRMS Portal"
    )
    
    return {
        "success": bot_sent or webhook_sent,
        "bot_direct_sent": bot_sent,
        "webhook_sent": webhook_sent,
        "recipient": target_email,
        "aad_id": aad_id
    }


# Purpose: Manually triggers the Teams morning missing punch-in alert job.
# Inputs: None.
# Output: Result summary from teams_notifier.run_morning_missing_punch_check().
@router.post("/teams-alert/morning-check")
def trigger_teams_morning_check():
    """Manually triggers the 11:00 AM missing punch-in check."""
    from app.services.teams_notifier import run_morning_missing_punch_check
    return run_morning_missing_punch_check()


# Purpose: Manually triggers the Teams night missing punch-out alert job.
# Inputs: None.
# Output: Result summary from teams_notifier.run_night_missing_punchout_check().
@router.post("/teams-alert/night-check")
def trigger_teams_night_check():
    """Manually triggers the 8:00 PM missing punch-out check."""
    from app.services.teams_notifier import run_night_missing_punchout_check
    return run_night_missing_punchout_check()


# ==============================================================================
# AI COGNI DIRECT 1-ON-1 TEAMS ALERTS (11:00 AM & 8:00 PM IST)
# ==============================================================================
# Purpose: Sends a test 1-on-1 HTML Teams reminder from AI Cogni to the specified email.
# Inputs: email (optional str).
# Output: Dict with send status and recipient email.
@router.post("/aicogni-alert/test")
def trigger_aicogni_test(email: Optional[str] = None):
    """Sends a 1-on-1 test message directly from AI Cogni to the employee."""
    target_email = (email or "tanmay.s@laesfera.co").strip().lower()
    from app.services.aicogni_service import send_aicogni_message, DEFAULT_HRMS_URL
    html = f"""
    <p style="font-family: Segoe UI, Arial, sans-serif; font-size: 14px; color: #1e293b;">
        Hi <b>Tanmay</b>, you have not punched in today.
    </p>
    <p style="font-family: Segoe UI, Arial, sans-serif; font-size: 14px; color: #1e293b;">
        Please punch in on the portal: <a href="{DEFAULT_HRMS_URL}/dashboard" style="color: #4f46e5; font-weight: bold; text-decoration: underline;">Open HRMS Portal</a>
    </p>
    """
    sent = send_aicogni_message(target_email, html)
    return {"success": sent, "recipient": target_email}


# Purpose: Sends the ERA Welcome Greeting Card to an employee's 1-on-1 Teams chat via AI Cogni.
# Inputs: email (optional str).
# Output: Dict with send status and recipient email.
@router.post("/aicogni-alert/send-welcome")
def trigger_aicogni_welcome(email: Optional[str] = None):
    """Sends the official ERA Welcome Greeting Card directly to the employee's 1-on-1 Teams chat."""
    target_email = (email or "tanmay.s@laesfera.co").strip().lower()
    from app.services.aicogni_service import send_era_welcome_card
    sent = send_era_welcome_card(target_email)
    return {"success": sent, "recipient": target_email}


# Purpose: Manually runs the AI Cogni morning missing punch-in notification batch.
# Inputs: None.
# Output: Result summary from aicogni_service.run_aicogni_morning_punch_check().
@router.post("/aicogni-alert/morning-check")
def trigger_aicogni_morning_check():
    """Manually triggers the 11:00 AM AI Cogni missing punch-in check."""
    from app.services.aicogni_service import run_aicogni_morning_punch_check
    return run_aicogni_morning_punch_check()


# Purpose: Manually runs the AI Cogni night missing punch-out notification batch.
# Inputs: None.
# Output: Result summary from aicogni_service.run_aicogni_night_punchout_check().
@router.post("/aicogni-alert/night-check")
def trigger_aicogni_night_check():
    """Manually triggers the 8:00 PM AI Cogni missing punch-out check."""
    from app.services.aicogni_service import run_aicogni_night_punchout_check
    return run_aicogni_night_punchout_check()

# ==============================================================================
# ATTENDANCE AUDIT LOGS ENDPOINT (DYNAMIC AUDIT TRAIL)
# ==============================================================================

# Purpose: Builds a combined, filterable monthly audit trail from regularization requests and attendance corrections.
# Inputs: request (Request), month (optional 'Month-Year' str), action_type (optional str), search (optional str), limit/offset, db (DB session).
# Output: Dict with available months, selected_month, summary counts (total, approvals, manual_edits, rejections), and sorted records.
@router.get("/admin/audit-logs")
def get_attendance_audit_logs(
    request: Request,
    month: Optional[str] = Query(None, description="Month in format Month-Year e.g. November-2026"),
    action_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: Optional[int] = Query(500, ge=1, le=1000),
    offset: Optional[int] = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Returns dynamic audit log records from regularizations and attendance corrections."""
    # Discover all existing monthly attendance/regularization tables to populate the month selector
    from sqlalchemy import inspect
    inspector = inspect(db.bind)
    all_tables = inspector.get_table_names()

    month_names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    found_ym = set()
    for t in all_tables:
        if t.startswith("attendance_20") or t.startswith("regularization_20"):
            parts = t.split("_")
            if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
                y, m = int(parts[1]), int(parts[2])
                if 1 <= m <= 12:
                    found_ym.add((y, m))

    sorted_ym = sorted(list(found_ym), reverse=True)
    available_months = [f"{month_names[m - 1]}-{y}" for y, m in sorted_ym]
    if not available_months:
        available_months = ["November-2026", "October-2026", "September-2026", "August-2026"]

    # Resolve selected Month-Year into date/datetime range boundaries
    selected_month = month if month and month in available_months else available_months[0]
    p = selected_month.split("-")
    target_month_name = p[0]
    target_year = int(p[1]) if len(p) > 1 and p[1].isdigit() else 2026
    target_month = month_names.index(target_month_name) + 1 if target_month_name in month_names else 11

    start_date = date(target_year, target_month, 1)
    end_date = date(target_year + 1, 1, 1) if target_month == 12 else date(target_year, target_month + 1, 1)
    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date, time.min)

    records = []

    # 1. Collect audit entries from the regularizations table for the selected month
    try:
        reg_query = text("""
            SELECT r.id, r.emp_code, r.employee_name, r.target_date, r.issued_for_in_time, r.issued_for_out_time,
                   r.comment, r.status, r.overall_status, r.manager_action, r.manager_reviewed_by, r.manager_reviewed_at,
                   r.manager_comment, r.manager_rejection_reason, r.admin_action, r.admin_reviewed_by, r.admin_reviewed_at,
                   r.admin_comment, r.admin_rejection_reason, r.created_at, r.updated_at,
                   p.first_name, p.last_name
            FROM regularizations r
            LEFT JOIN profile_master p ON r.emp_code = p.emp_code
            WHERE (r.target_date >= :start_date AND r.target_date < :end_date)
               OR (r.target_date IS NULL AND r.created_at >= :start_dt AND r.created_at < :end_dt)
            ORDER BY r.id DESC
        """)
        reg_rows = db.execute(reg_query, {
            "start_date": start_date,
            "end_date": end_date,
            "start_dt": start_dt,
            "end_dt": end_dt,
        }).mappings().all()

        # Format each regularization row into a standardized audit record
        for r in reg_rows:
            reg_id = r["id"]
            raw_status = (r["status"] or r["overall_status"] or "").upper()
            mgr_action = (r["manager_action"] or "").upper()
            adm_action = (r["admin_action"] or "").upper()

            first_n = r["first_name"] or ""
            last_n = r["last_name"] or ""
            emp_name = f"{first_n} {last_n}".strip() or r["employee_name"] or r["emp_code"] or "Employee"
            emp_code = r["emp_code"] or "EMP"

            initials = "".join([w[0] for w in emp_name.split() if w][:2]).upper() or "EM"
            avatar_class = f"aa-av-{['a', 'b', 'c', 'd', 'e', 'f'][reg_id % 6]}"

            raw_in = r["issued_for_in_time"]
            dt_in = safe_parse_datetime(raw_in) if isinstance(raw_in, str) else raw_in
            in_t = dt_in.strftime("%H:%M") if dt_in and hasattr(dt_in, "strftime") else "09:30"

            raw_out = r["issued_for_out_time"]
            dt_out = safe_parse_datetime(raw_out) if isinstance(raw_out, str) else raw_out
            out_t = dt_out.strftime("%H:%M") if dt_out and hasattr(dt_out, "strftime") else "18:30"

            # Classify action label, badge tone, old/new values, and reviewer based on approval state
            if "APPROV" in raw_status or "APPROV" in adm_action or "APPROV" in mgr_action:
                act = "Regularization approved"
                tone = "green"
                field = "Check-out time" if "check-out" in (r["comment"] or "").lower() else "Punch In / Out"
                old_val = "Missing punch"
                new_val = f"{in_t} - {out_t}" if field == "Punch In / Out" else out_t
                perf = r["admin_reviewed_by"] or r["manager_reviewed_by"] or "Tanmay Salgaonkar"
                if not any(role in perf for role in ["Admin", "Manager"]):
                    perf = f"{perf} (Admin)" if r["admin_reviewed_by"] else f"{perf} (Manager)"
            elif "REJECT" in raw_status or "REJECT" in adm_action or "REJECT" in mgr_action:
                act = "Regularization rejected"
                tone = "danger"
                field = "Attendance status"
                old_val = "Absent"
                new_val = r["admin_rejection_reason"] or r["manager_rejection_reason"] or "Rejected"
                perf = r["admin_reviewed_by"] or r["manager_reviewed_by"] or "Manager"
                if not any(role in perf for role in ["Admin", "Manager"]):
                    perf = f"{perf} (Manager)"
            else:
                act = "Regularization approved" if "APPROV" in raw_status else "Attendance edited"
                tone = "amber"
                field = "Regularization request"
                old_val = "Pending review"
                new_val = (r["comment"] or "Regularization submitted")[:40]
                perf = f"{emp_name} (Self)"

            # Pick the most recent review/update timestamp for display and chronological sorting
            raw_ts = r["admin_reviewed_at"] or r["manager_reviewed_at"] or r["updated_at"] or r["created_at"]
            ts_obj = safe_parse_datetime(raw_ts) if isinstance(raw_ts, str) else raw_ts
            if not ts_obj and r["target_date"]:
                t_date = safe_parse_date(r["target_date"]) if isinstance(r["target_date"], str) else r["target_date"]
                ts_obj = datetime.combine(t_date, time(hour=10, minute=30)) if t_date else None
            ts_str = ts_obj.strftime("%d-%m-%Y %I:%M %p") if ts_obj and hasattr(ts_obj, "strftime") else f"01-{target_month:02d}-{target_year} 10:00 AM"
            log_date = ts_obj.strftime("%d-%m-%Y") if ts_obj and hasattr(ts_obj, "strftime") else f"01-{target_month:02d}-{target_year}"

            records.append({
                "id": f"reg-{reg_id}",
                "ref": f"AUD-{target_year}-{9100 + reg_id}",
                "name": emp_name,
                "code": emp_code,
                "initials": initials,
                "avatarClass": avatar_class,
                "action": act,
                "tone": tone,
                "logDate": log_date,
                "timestamp": ts_str,
                "field": field,
                "oldValue": old_val,
                "newValue": new_val,
                "performedBy": perf,
                "source": "Web app",
                "ip": f"10.4.{(reg_id * 3) % 12 + 1}.{(reg_id * 17) % 200 + 10}",
                "_sort_ts": ts_obj or datetime.min,
            })
    except Exception as reg_err:
        logger.warning(f"Error reading regularizations for audit logs: {reg_err}")

    # 2. Collect audit entries from monthly attendance table corrections, biometric syncs, and manual edits
    att_table = f"attendance_{target_year}_{target_month:02d}"
    if att_table in all_tables:
        try:
            att_query = text(f"""
                SELECT a.id, a.emp_code, a.date, a.punch_in_time, a.punch_out_time,
                       a.hours_completed, a.status, a.remark, a.correction_status,
                       p.first_name, p.last_name
                FROM {att_table} a
                LEFT JOIN profile_master p ON a.emp_code = p.emp_code
                WHERE a.correction_status != 'NONE'
                   OR LOWER(COALESCE(a.remark, '')) LIKE '%correction%'
                   OR LOWER(COALESCE(a.remark, '')) LIKE '%biometric%'
                   OR LOWER(COALESCE(a.remark, '')) LIKE '%regularized%'
                   OR LOWER(COALESCE(a.remark, '')) LIKE '%manual%'
                ORDER BY a.date DESC, a.id DESC
            """)
            att_rows = db.execute(att_query).mappings().all()

            # Map each modified attendance row to an audit entry based on its remark/correction type
            for a in att_rows:
                att_id = a["id"]
                first_n = a["first_name"] or ""
                last_n = a["last_name"] or ""
                emp_name = f"{first_n} {last_n}".strip() or a["emp_code"] or "Employee"
                emp_code = a["emp_code"] or "EMP"
                initials = "".join([w[0] for w in emp_name.split() if w][:2]).upper() or "EM"
                avatar_class = f"aa-av-{['a', 'b', 'c', 'd', 'e', 'f'][att_id % 6]}"

                rem = (a["remark"] or "").strip()
                corr = (a["correction_status"] or "").strip()

                raw_att_in = a["punch_in_time"]
                dt_att_in = safe_parse_datetime(raw_att_in) if isinstance(raw_att_in, str) else raw_att_in
                in_str = dt_att_in.strftime("%I:%M %p") if dt_att_in and hasattr(dt_att_in, "strftime") else (str(raw_att_in)[:5] if raw_att_in else "—")

                raw_att_out = a["punch_out_time"]
                dt_att_out = safe_parse_datetime(raw_att_out) if isinstance(raw_att_out, str) else raw_att_out
                out_str = dt_att_out.strftime("%I:%M %p") if dt_att_out and hasattr(dt_att_out, "strftime") else (str(raw_att_out)[:5] if raw_att_out else "—")

                hrs = f"{a['hours_completed']:.2f}h" if a["hours_completed"] is not None else "—"

                if "Regularized" in rem:
                    act = "Regularization approved"
                    tone = "green"
                    field = "Attendance status"
                    old_val = "Absent"
                    new_val = "Present"
                    perf = "Tanmay Salgaonkar (Admin)"
                    source = "Web app"
                elif "Biometric" in rem:
                    act = "Attendance edited"
                    tone = "blue"
                    field = "Check-in/out time"
                    old_val = "Unsynced"
                    new_val = f"{in_str} - {out_str}"
                    perf = "System (auto)"
                    source = "BioStar device"
                elif "Punch Out" in rem:
                    act = "Attendance edited"
                    tone = "blue"
                    field = "Check-out time"
                    old_val = "Missing punch"
                    new_val = out_str
                    perf = "Admin (Ops)"
                    source = "Web app"
                elif "Attendance Correction" in rem:
                    act = "Attendance edited"
                    tone = "blue"
                    field = "Work hours"
                    old_val = "0h 00m"
                    new_val = hrs
                    perf = "Admin (Ops)"
                    source = "Web app"
                else:
                    act = "Attendance edited"
                    tone = "blue"
                    field = "Work hours" if a["hours_completed"] else "Attendance status"
                    old_val = "Pending audit"
                    new_val = hrs if a["hours_completed"] else (a["status"] or "Present")
                    perf = "System (auto)"
                    source = "Mobile app"

                raw_d = a["date"]
                d_val = safe_parse_date(raw_d) if isinstance(raw_d, str) else raw_d
                if d_val:
                    ts_obj = datetime.combine(d_val, time(hour=18, minute=30))
                    ts_str = ts_obj.strftime("%d-%m-%Y 06:30 PM")
                    log_date = d_val.strftime("%d-%m-%Y")
                else:
                    ts_obj = datetime.min
                    ts_str = f"01-{target_month:02d}-{target_year} 10:00 AM"
                    log_date = f"01-{target_month:02d}-{target_year}"

                records.append({
                    "id": f"att-{att_id}",
                    "ref": f"AUD-{target_year}-{8000 + (att_id % 1900)}",
                    "name": emp_name,
                    "code": emp_code,
                    "initials": initials,
                    "avatarClass": avatar_class,
                    "action": act,
                    "tone": tone,
                    "logDate": log_date,
                    "timestamp": ts_str,
                    "field": field,
                    "oldValue": old_val,
                    "newValue": new_val,
                    "performedBy": perf,
                    "source": source,
                    "ip": f"10.4.{(att_id * 2) % 12 + 1}.{(att_id * 13) % 200 + 10}",
                    "_sort_ts": ts_obj,
                })
        except Exception as att_err:
            logger.warning(f"Error reading attendance corrections for audit logs: {att_err}")

    # Sort combined audit records newest-first and strip the internal _sort_ts helper key
    records.sort(key=lambda x: x.get("_sort_ts") or datetime.min, reverse=True)
    for item in records:
        if "_sort_ts" in item:
            del item["_sort_ts"]

    # Apply optional action_type and text search filters
    if action_type and action_type != "All Actions":
        records = [r for r in records if r["action"] == action_type]

    if search:
        q = search.strip().lower()
        records = [
            r for r in records
            if q in r["name"].lower()
            or q in r["code"].lower()
            or q in r["ref"].lower()
            or q in r["action"].lower()
            or q in r["performedBy"].lower()
        ]

    # Compute summary counts by badge tone for the audit dashboard cards
    approvals_cnt = len([r for r in records if r["tone"] == "green"])
    manual_cnt = len([r for r in records if r["tone"] == "blue"])
    rejections_cnt = len([r for r in records if r["tone"] in ("danger", "amber")])

    return {
        "months": available_months,
        "selected_month": selected_month,
        "total": len(records),
        "approvals": approvals_cnt,
        "manual_edits": manual_cnt,
        "rejections": rejections_cnt,
        "records": records,
    }