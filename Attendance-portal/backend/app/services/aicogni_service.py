# ==============================================================================
# QUICKCHEX HRMS BACKEND - AI COGNI TEAMS NOTIFICATION SERVICE
# Path: Attendance-portal/backend/app/services/aicogni_service.py
# Purpose: Sends 1-on-1 Microsoft Teams messages and scheduled attendance reminders
#          via Microsoft Graph as AI Cogni / ERA (morning missing punch-in and
#          9h 10m shift-completion punch-out reminders, excluding non-working days).
# Connected modules: app.main (scheduler), app.api.v1.endpoints.attendance_api,
#                    app.services.leave_service, app.db.session.SessionLocal,
#                    app.models.profile_model.Profile, app.models.leave (Holiday, LeaveRequest).
# ==============================================================================

# Standard library imports for environment variables, throttling, logging, dates, and type hints
import os
import time
import logging
from datetime import date, datetime, timedelta
from typing import Dict, Any, Optional, List
# Third-party HTTP client and SQLAlchemy database utilities
import requests
from sqlalchemy.orm import Session
from sqlalchemy import text

# Application database session factory and ORM models
from app.db.session import SessionLocal
from app.models.profile_model import Profile
from app.models.leave import Holiday, LeaveRequest

# Service logger and fallback HRMS portal URL used in Teams message links
logger = logging.getLogger("aicogni_teams")

DEFAULT_HRMS_URL = "https://lahrms.laesfera.co:8200/login"

# In-memory cache for the delegated Graph access token, expiry timestamp, and bot user ID
_token_cache = {
    "access_token": None,
    "expires_at": datetime.min,
    "my_user_id": None
}

# In-memory caches mapping corporate email to Azure AD user ID and 1-on-1 Teams chat ID
_user_aad_cache: Dict[str, str] = {}
_user_chat_cache: Dict[str, str] = {}
# Daily deduplication set so each employee receives at most one 9h 10m reminder per day
_sent_9hr_reminders: set = set()


# Purpose: Reads Azure AD and AI Cogni OAuth credentials from environment variables.
# Inputs: None (reads AICOGNI_* and TEAMS_* environment variables).
# Outputs: Dict with tenant_id, client_id, client_secret, and refresh_token strings.
def get_credentials() -> Dict[str, str]:
    # Return credential values with TEAMS_* fallbacks for shared Azure app settings
    return {
        "tenant_id": os.getenv("AICOGNI_TENANT_ID") or os.getenv("TEAMS_TENANT_ID", "").strip(),
        "client_id": os.getenv("AICOGNI_CLIENT_ID") or os.getenv("TEAMS_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("AICOGNI_CLIENT_SECRET") or os.getenv("TEAMS_CLIENT_SECRET", "").strip(),
        "refresh_token": os.getenv("AICOGNI_REFRESH_TOKEN", "").strip()
    }


# Purpose: Returns a valid Microsoft Graph delegated access token, refreshing it if expired.
# Inputs: None (uses _token_cache and get_credentials).
# Outputs: Bearer access token string, or None if credentials are missing or refresh fails.
def get_aicogni_access_token() -> Optional[str]:
    """Redeems a valid Microsoft Graph delegated access token using the refresh token."""
    global _token_cache

    # Return cached token if it is still valid
    if _token_cache["access_token"] and datetime.utcnow() < _token_cache["expires_at"]:
        return _token_cache["access_token"]

    # Load OAuth credentials and abort if no refresh token is configured
    creds = get_credentials()
    if not creds["refresh_token"]:
        logger.error("[AI Cogni] Missing AICOGNI_REFRESH_TOKEN in .env")
        return None

    # Build Azure AD token endpoint URL and OAuth refresh_token request payload
    token_url = f"https://login.microsoftonline.com/{creds['tenant_id']}/oauth2/v2.0/token"
    payload = {
        "client_id": creds["client_id"],
        "client_secret": creds["client_secret"],
        "grant_type": "refresh_token",
        "refresh_token": creds["refresh_token"],
        "scope": "https://graph.microsoft.com/.default offline_access"
    }

    # Request a fresh access token from Microsoft Identity Platform
    try:
        resp = requests.post(token_url, data=payload, timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            _token_cache["access_token"] = data["access_token"]
            _token_cache["expires_at"] = datetime.utcnow() + timedelta(minutes=50)

            # Store rotated refresh token in the local dict if provided
            if data.get("refresh_token"):
                creds["refresh_token"] = data["refresh_token"]

            logger.info("[AI Cogni] Access token refreshed successfully.")
            return _token_cache["access_token"]
        else:
            logger.error(f"[AI Cogni] Failed to refresh token: {resp.status_code} {resp.text}")
            return None
    except Exception as e:
        logger.error(f"[AI Cogni] Exception during token refresh: {e}")
        return None


# Purpose: Fetches and caches the Microsoft Graph user ID of the AI Cogni sender account.
# Inputs: None.
# Outputs: Sender Azure AD user ID string, or None on failure.
def get_aicogni_user_id() -> Optional[str]:
    """Retrieves AI Cogni's own user ID."""
    global _token_cache
    # Return cached sender user ID when available
    if _token_cache["my_user_id"]:
        return _token_cache["my_user_id"]

    # Obtain access token before querying Graph /me
    token = get_aicogni_access_token()
    if not token:
        return None

    # Query Microsoft Graph /me endpoint for the signed-in account ID
    try:
        resp = requests.get(
            "https://graph.microsoft.com/v1.0/me?$select=id",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10
        )
        if resp.status_code == 200:
            uid = resp.json().get("id")
            _token_cache["my_user_id"] = uid
            return uid
    except Exception as e:
        logger.error(f"[AI Cogni] Exception getting own user ID: {e}")
    return None


# Purpose: Looks up and caches an employee's Azure AD Object ID using their corporate email.
# Inputs: email (employee corporate email string).
# Outputs: Azure AD Object ID string, or None if not found or on error.
def resolve_employee_aad_id(email: str) -> Optional[str]:
    """Looks up employee's Azure AD Object ID by corporate email."""
    if not email:
        return None

    # Normalize email and check the in-memory AAD cache first
    clean = email.strip().lower()
    if clean in _user_aad_cache:
        return _user_aad_cache[clean]

    # Obtain Graph access token
    token = get_aicogni_access_token()
    if not token:
        return None

    # Query Microsoft Graph users endpoint for the employee's AAD ID
    try:
        url = f"https://graph.microsoft.com/v1.0/users/{clean}?$select=id,mail,displayName"
        resp = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=10)
        if resp.status_code == 200:
            aad_id = resp.json().get("id")
            if aad_id:
                _user_aad_cache[clean] = aad_id
                return aad_id
        else:
            logger.warning(f"[AI Cogni] Employee {clean} not found in Azure AD: {resp.status_code}")
    except Exception as e:
        logger.error(f"[AI Cogni] Exception resolving employee {clean}: {e}")
    return None


# Purpose: Gets or creates a 1-on-1 Microsoft Teams chat between AI Cogni and an employee.
# Inputs: employee_email (recipient corporate email string).
# Outputs: Teams chat ID string, or None if user resolution or chat creation fails.
def get_or_create_1on1_chat(employee_email: str) -> Optional[str]:
    """Gets or creates the 1-on-1 Teams chat between AI Cogni and the employee."""
    # Check cached chat ID for this email first
    clean = employee_email.strip().lower()
    if clean in _user_chat_cache:
        return _user_chat_cache[clean]

    # Resolve both the AI Cogni sender ID and employee Azure AD ID
    my_id = get_aicogni_user_id()
    emp_aad_id = resolve_employee_aad_id(clean)

    if not my_id or not emp_aad_id:
        return None

    # Prepare Graph request headers and oneOnOne chat membership payload
    token = get_aicogni_access_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    chat_payload = {
        "chatType": "oneOnOne",
        "members": [
            {
                "@odata.type": "#microsoft.graph.aadUserConversationMember",
                "roles": ["owner"],
                "user@odata.bind": f"https://graph.microsoft.com/v1.0/users('{my_id}')"
            },
            {
                "@odata.type": "#microsoft.graph.aadUserConversationMember",
                "roles": ["owner"],
                "user@odata.bind": f"https://graph.microsoft.com/v1.0/users('{emp_aad_id}')"
            }
        ]
    }

    # Call Graph /chats to retrieve or create the 1-on-1 chat and cache its ID
    try:
        resp = requests.post("https://graph.microsoft.com/v1.0/chats", headers=headers, json=chat_payload, timeout=12)
        if resp.status_code in [200, 201]:
            chat_id = resp.json().get("id")
            _user_chat_cache[clean] = chat_id
            return chat_id
        else:
            logger.error(f"[AI Cogni] Failed to create chat with {clean}: {resp.status_code} {resp.text}")
    except Exception as e:
        logger.error(f"[AI Cogni] Exception creating chat with {clean}: {e}")
    return None


# Purpose: Sends an HTML message to an employee's 1-on-1 Microsoft Teams chat.
# Inputs: employee_email (recipient email), html_content (HTML body string).
# Outputs: True if sent successfully, False otherwise.
def send_aicogni_message(employee_email: str, html_content: str) -> bool:
    """Sends a rich HTML message to the employee's personal 1-on-1 Teams chat from AI Cogni."""
    # Ensure a 1-on-1 chat exists for the recipient
    chat_id = get_or_create_1on1_chat(employee_email)
    if not chat_id:
        return False

    # Prepare Graph API authorization headers and HTML message body
    token = get_aicogni_access_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    msg_payload = {
        "body": {
            "contentType": "html",
            "content": html_content
        }
    }

    # Post the message to the employee's Teams chat
    try:
        url = f"https://graph.microsoft.com/v1.0/chats/{chat_id}/messages"
        resp = requests.post(url, headers=headers, json=msg_payload, timeout=12)
        if resp.status_code in [200, 201]:
            logger.info(f"[AI Cogni] Sent direct message to {employee_email}")
            return True
        else:
            logger.error(f"[AI Cogni] Failed to send message to {employee_email}: {resp.status_code} {resp.text}")
            return False
    except Exception as e:
        logger.error(f"[AI Cogni] Exception sending message to {employee_email}: {e}")
        return False


# Purpose: Sends the ERA HR AI Assistant welcome card to an employee via 1-on-1 Teams chat.
# Inputs: employee_email (corporate email), employee_name (optional display name).
# Outputs: True if the welcome message was sent, False otherwise.
def send_era_welcome_card(employee_email: str, employee_name: Optional[str] = None) -> bool:
    """
    Sends the official ERA welcome greeting card directly to the employee's 1-on-1 Teams chat.
    Includes quick action chips for leaves, attendance, and manager lookups.
    """
    # Normalize email and derive fallback greeting name from email prefix if omitted
    clean_email = employee_email.strip().lower()
    name = employee_name or clean_email.split("@")[0].capitalize()

    # Build HTML welcome card with sample prompt chips and portal link

    html = f"""
    <div style="font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; max-width: 480px; padding: 20px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff; box-shadow: 0 2px 4px rgba(0,0,0,0.05);">
        <div style="display: flex; align-items: center; margin-bottom: 12px;">
            <span style="font-size: 18px; margin-right: 8px;">🤖</span>
            <span style="font-weight: 700; color: #1e293b; font-size: 15px;">ERA – LA ESFERA HR AI Assistant</span>
        </div>
        <p style="margin: 0 0 10px 0; color: #0f172a; font-size: 14px; font-weight: 600;">
            👋 Hello {name}! I am your LA ESFERA HR AI Assistant.
        </p>
        <p style="margin: 0 0 16px 0; color: #475569; font-size: 13.5px; line-height: 1.5;">
            You can ask about your <b>leave balances</b>, <b>today's punch status</b>, <b>reporting manager</b>, or even <b>apply for leaves directly</b> here!
        </p>
        <div style="display: flex; flex-direction: column; gap: 8px; margin-bottom: 16px;">
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #334155;">
                💬 <i>"Apply 1 day casual leave for tomorrow"</i>
            </div>
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #334155;">
                💬 <i>"How many leaves have I taken?"</i>
            </div>
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #334155;">
                💬 <i>"Did I punch in today?"</i>
            </div>
            <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 12px; font-size: 13px; color: #334155;">
                💬 <i>"Who is my manager?"</i>
            </div>
        </div>
        <div style="border-top: 1px solid #e2e8f0; padding-top: 12px; display: flex; justify-content: space-between; align-items: center;">
            <a href="{DEFAULT_HRMS_URL}" style="font-size: 13px; font-weight: 600; color: #2563eb; text-decoration: underline;">
                Open HRMS Portal →
            </a>
            <span style="font-size: 11px; color: #94a3b8;">
                ERA • hrms@laesfera.co
            </span>
        </div>
    </div>
    """
    # Send the formatted welcome card via 1-on-1 Teams chat
    return send_aicogni_message(clean_email, html)


# ── Calendar & Exclusion Rules ──────────────────────────────────────────────

# Purpose: Checks whether a date falls on the 4th Saturday of its month.
# Inputs: d (date object).
# Outputs: True if d is a Saturday between day 22 and 28, False otherwise.
def is_fourth_saturday(d: date) -> bool:
    """Checks if date is the 4th Saturday of the month (always day 22 through 28)."""
    return d.weekday() == 5 and 22 <= d.day <= 28


# Purpose: Checks whether a date is a Sunday.
# Inputs: d (date object).
# Outputs: True if weekday is Sunday (6), False otherwise.
def is_sunday(d: date) -> bool:
    """Checks if date is Sunday (weekday 6)."""
    return d.weekday() == 6


# Purpose: Checks whether automated attendance reminders should be skipped for the given date.
# Inputs: today (date object), db (SQLAlchemy Session).
# Outputs: Tuple of (should_skip: bool, reason: str).
def is_skip_day(today: date, db: Session) -> tuple[bool, str]:
    """
    Evaluates all corporate exclusion rules:
    - Sundays
    - 4th Saturday
    - Official company holidays
    """
    # Skip weekly off on Sunday and company-off 4th Saturday
    if is_sunday(today):
        return True, "Sunday (Weekly Off)"

    if is_fourth_saturday(today):
        return True, "4th Saturday (Company Holiday)"

    # Query official company holidays table for today's date
    try:
        holiday = db.query(Holiday).filter(Holiday.holiday_date == today).first()
        if holiday:
            h_name = holiday.name or getattr(holiday, "title", "Company Holiday")
            return True, f"Official Holiday: {h_name}"
    except Exception as e:
        logger.warning(f"[AI Cogni] Could not check holidays: {e}")
        db.rollback()

    return False, ""


# Purpose: Normalizes employee codes into uppercase variants with and without the 'LE' prefix.
# Inputs: codes (iterable of employee code strings).
# Outputs: Set of normalized uppercase employee code variants.
def normalize_code_set(codes) -> set:
    """Returns a set containing both with/without 'LE' prefix, space-free, and trimmed representations."""
    res = set()
    # Normalize each non-empty code and store both LE-prefixed and bare variants
    for c in codes:
        if not c:
            continue
        cleaned = str(c).strip().upper().replace(" ", "")
        res.add(cleaned)
        if cleaned.startswith("LE"):
            res.add(cleaned[2:])
        else:
            res.add(f"LE{cleaned}")
    return res


# ── Scheduled Checks ────────────────────────────────────────────────────────

# Purpose: Runs the 11:00 AM missing punch-in check and sends Teams reminders to missing employees.
# Inputs: None (opens its own database session).
# Outputs: Summary dictionary with status, counts, and notified employee names.
def run_aicogni_morning_punch_check() -> Dict[str, Any]:
    """
    Runs daily at 11:00 AM IST:
    1. Skips Sundays, 4th Saturday, official holidays.
    2. Identifies employees who have not punched in and are not on approved leave.
    3. AI Cogni personally direct-messages each missing employee on Teams.
    """
    today = date.today()
    logger.info(f"[AI Cogni] Running 11:00 AM Missing Punch-In Check for {today}...")

    # Open database session for attendance, leave, and profile queries
    db: Session = SessionLocal()
    try:
        # Stop early on Sundays, 4th Saturdays, and official holidays
        skip, reason = is_skip_day(today, db)
        if skip:
            logger.info(f"[AI Cogni] Skipping morning alert: {reason}")
            return {"status": "skipped", "reason": reason}

        # Query employees on approved leave today so they are excluded from alerts
        on_leave_codes = set()
        try:
            approved_leaves = db.execute(text("""
                SELECT DISTINCT UPPER(emp_code) as code 
                FROM leave_requests 
                WHERE status ILIKE 'approved' 
                  AND :today BETWEEN start_date AND end_date
            """), {"today": today}).fetchall()
            on_leave_codes = normalize_code_set([row[0] for row in approved_leaves if row[0]])
        except Exception as leave_err:
            logger.warning(f"[AI Cogni] Leave query error: {leave_err}")
            db.rollback()

        # Query monthly attendance table for employees who already punched in or are marked WFH/present
        tname = f"attendance_{today.year}_{today.month:02d}"
        punched_in_codes = set()
        try:
            punched_rows = db.execute(text(f"""
                SELECT DISTINCT UPPER(emp_code) 
                FROM {tname} 
                WHERE date = :today 
                  AND (
                      punch_in_time IS NOT NULL 
                      OR status ILIKE 'present' 
                      OR status ILIKE 'punched in' 
                      OR status ILIKE 'half day' 
                      OR status ILIKE 'late' 
                      OR status ILIKE 'on time' 
                      OR status ILIKE '%wfh%' 
                      OR status ILIKE '%work from home%'
                  )
            """), {"today": today}).fetchall()
            punched_in_codes = normalize_code_set([r[0] for r in punched_rows if r[0]])
        except Exception as tbl_err:
            logger.warning(f"[AI Cogni] Attendance table error {tname}: {tbl_err}")
            db.rollback()

        # Query approved regularizations for today (fallback if overall_status/date columns differ)
        reg_tname = f"regularization_{today.year}_{today.month:02d}"
        try:
            reg_rows = db.execute(text(f"""
                SELECT DISTINCT UPPER(emp_code) 
                FROM {reg_tname} 
                WHERE (target_date = :today OR date = :today) 
                  AND (status ILIKE 'approved' OR overall_status ILIKE 'approved')
            """), {"today": today}).fetchall()
            punched_in_codes.update(normalize_code_set([r[0] for r in reg_rows if r[0]]))
        except Exception as reg_err:
            db.rollback()
            try:
                reg_rows = db.execute(text(f"""
                    SELECT DISTINCT UPPER(emp_code) 
                    FROM {reg_tname} 
                    WHERE target_date = :today
                """), {"today": today}).fetchall()
                punched_in_codes.update(normalize_code_set([r[0] for r in reg_rows if r[0]]))
            except Exception:
                db.rollback()

        # Load profiles and filter out inactive, terminated, resigned, or suspended employees
        all_profiles = db.query(Profile).filter(Profile.emp_code.isnot(None)).all()
        active_employees = [
            emp for emp in all_profiles
            if not emp.employment_status or emp.employment_status.strip().lower() not in (
                "inactive", "terminated", "resigned", "archived", "disabled", "suspended", "relieved", "left"
            )
        ]

        # Collect active employees with corporate email who are neither punched in nor on leave
        missing_employees = []
        for emp in active_employees:
            raw_code = (emp.emp_code or "").strip().upper()
            code = raw_code.replace(" ", "")
            clean_num = code[2:] if code.startswith("LE") else code
            if not code or code in on_leave_codes or clean_num in on_leave_codes or code in punched_in_codes or clean_num in punched_in_codes:
                continue

            full_name = f"{emp.first_name or ''} {emp.last_name or ''}".strip() or code
            first_name = emp.first_name or full_name
            email = (emp.email or "").strip().lower()

            if email:
                missing_employees.append({
                    "code": code,
                    "first_name": first_name,
                    "name": full_name,
                    "email": email
                })

        logger.info(f"[AI Cogni] Found {len(missing_employees)} employees missing punch-in at 11:00 AM.")

        # Return early when everyone is accounted for
        if not missing_employees:
            return {"status": "success", "message": "All employees punched in or on leave.", "missing_count": 0}

        # Send a 1-on-1 Teams reminder to each missing employee with rate-limit throttling
        date_str = today.strftime("%d %b %Y (%A)")
        sent_count = 0
        failed_count = 0

        for emp in missing_employees:
            # Build HTML reminder card for missing punch-in
            html = f"""
            <div style="font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; max-width: 480px; padding: 18px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
                <div style="margin-bottom: 12px;">
                    <span style="background-color: #fef3c7; color: #b45309; padding: 4px 10px; border-radius: 20px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">
                        ⏰ Attendance Alert
                    </span>
                </div>
                <h3 style="margin: 0 0 8px 0; color: #0f172a; font-size: 16px; font-weight: 600;">
                    Missing Punch-In Notice
                </h3>
                <p style="margin: 0 0 14px 0; color: #475569; font-size: 13.5px; line-height: 1.5;">
                    Hi <b>{emp['first_name']}</b>, our system noticed that you haven't clocked in today (<b>{date_str}</b>) by 11:00 AM.
                </p>
                <div style="background-color: #f8fafc; border-left: 3px solid #f59e0b; padding: 10px 14px; border-radius: 0 6px 6px 0; margin-bottom: 16px;">
                    <span style="font-size: 12.5px; color: #64748b;">
                        ⚠️ If you are working today, please clock in to avoid being marked as absent.
                    </span>
                </div>
                <div style="margin-bottom: 14px;">
                    <a href="{DEFAULT_HRMS_URL}" style="font-size: 14px; font-weight: 600; text-decoration: underline;">
                        🚀 Clock In on HRMS →
                    </a>
                </div>
                <div style="border-top: 1px solid #f1f5f9; padding-top: 10px; font-size: 11px; color: #94a3b8;">
                    ERA • La Esfera HRMS Assistant
                </div>
            </div>
            """

            # Send message and pause briefly to stay within Graph API rate limits
            if send_aicogni_message(emp["email"], html):
                sent_count += 1
            else:
                failed_count += 1
            time.sleep(1.0)  # Throttling to respect Azure Graph API rate limits (avoid 429 quota error)

        return {
            "status": "completed",
            "date": str(today),
            "missing_count": len(missing_employees),
            "sent_count": sent_count,
            "failed_count": failed_count,
            "employees": [m["name"] for m in missing_employees]
        }

    except Exception as e:
        logger.error(f"[AI Cogni] Error in morning punch check: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        # Always close the database session
        db.close()


# Purpose: Checks for employees who completed 9h 10m since punch-in without punching out and sends one Teams reminder per day.
# Inputs: None (opens its own database session and updates _sent_9hr_reminders).
# Outputs: Summary dictionary with status, counts, and notified employee names.
def run_aicogni_night_punchout_check() -> Dict[str, Any]:
    """
    Dynamic 9-Hour 10-Minute Work Completion Check (runs periodically, e.g. every 10 mins):
    1. Skips Sundays, 4th Saturday, official holidays.
    2. Identifies employees who punched in today, have NOT punched out,
       and have completed at least 9 hours and 10 minutes from their punch-in time.
    3. Sends exactly ONE 1-on-1 Teams message per employee per day via ERA (hrms@laesfera.co).
    """
    global _sent_9hr_reminders
    today = date.today()
    now = datetime.now()
    # Calculate cutoff timestamp for 9 hours and 10 minutes of shift duration
    completion_cutoff = now - timedelta(hours=9, minutes=10)
    today_prefix = str(today)

    # Prune previous days from the daily deduplication set
    _sent_9hr_reminders = {k for k in _sent_9hr_reminders if k.startswith(today_prefix)}

    logger.info(f"[ERA] Running Dynamic 9h 10m Punch-Out Check for {today} at {now.strftime('%I:%M %p')}...")

    # Open database session for skip-day and attendance queries
    db: Session = SessionLocal()
    try:
        # Stop early on Sundays, 4th Saturdays, and official holidays
        skip, reason = is_skip_day(today, db)
        if skip:
            return {"status": "skipped", "reason": reason}

        # Query today's open punches past the 9h 10m cutoff joined with active employee profiles
        tname = f"attendance_{today.year}_{today.month:02d}"
        missing_punchouts = []
        try:
            rows = db.execute(text(f"""
                SELECT a.emp_code, a.punch_in_time, p.first_name, p.last_name, p.email
                FROM {tname} a
                LEFT JOIN profile_master p ON (
                    UPPER(REPLACE(TRIM(p.emp_code), ' ', '')) = UPPER(REPLACE(TRIM(a.emp_code), ' ', ''))
                    OR REPLACE(UPPER(REPLACE(TRIM(p.emp_code), ' ', '')), 'LE', '') = REPLACE(UPPER(REPLACE(TRIM(a.emp_code), ' ', '')), 'LE', '')
                )
                WHERE a.date = :today 
                  AND a.punch_in_time IS NOT NULL 
                  AND a.punch_out_time IS NULL
                  AND a.punch_in_time <= :cutoff
                  AND (a.status IS NULL OR (LOWER(a.status) NOT LIKE '%leave%' AND LOWER(a.status) NOT LIKE '%absent%'))
                  AND (p.employment_status IS NULL OR LOWER(p.employment_status) NOT IN ('inactive', 'terminated', 'resigned', 'archived', 'disabled', 'suspended', 'relieved', 'left'))
                ORDER BY a.punch_in_time ASC
            """), {"today": today, "cutoff": completion_cutoff}).mappings().all()

            # Filter out employees already notified today and format punch-in display time
            for r in rows:
                code = (r.get("emp_code") or "").strip().upper()
                cache_key = f"{today_prefix}:{code}"
                if cache_key in _sent_9hr_reminders:
                    continue

                full_name = f"{r.get('first_name') or ''} {r.get('last_name') or ''}".strip() or code
                first_name = r.get('first_name') or full_name
                email = (r.get("email") or "").strip().lower()
                in_time_val = r.get("punch_in_time")

                if isinstance(in_time_val, datetime):
                    in_time_display = in_time_val.strftime("%I:%M %p")
                else:
                    in_time_display = str(in_time_val)[11:16] if " " in str(in_time_val) else str(in_time_val)

                if email:
                    missing_punchouts.append({
                        "code": code,
                        "cache_key": cache_key,
                        "first_name": first_name,
                        "name": full_name,
                        "punch_in_display": in_time_display,
                        "email": email
                    })
        except Exception as tbl_err:
            logger.warning(f"[ERA] Error querying 9h 10m punchouts {tname}: {tbl_err}")

        logger.info(f"[ERA] Found {len(missing_punchouts)} employees ready for 9h 10m punch-out reminder.")

        # Return early if no new employees have crossed the 9h 10m threshold
        if not missing_punchouts:
            return {"status": "success", "message": "No new employees completed 9 hours 10 minutes without punch-out.", "count": 0}

        sent_count = 0
        failed_count = 0

        # Send one shift-completion Teams reminder per eligible employee and throttle API calls
        for emp in missing_punchouts:
            # Build HTML card for 9h 10m shift completion reminder
            html = f"""
            <div style="font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; max-width: 480px; padding: 18px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
                <div style="margin-bottom: 12px;">
                    <span style="background-color: #dcfce7; color: #15803d; padding: 4px 10px; border-radius: 20px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">
                        🎉 Shift Completed (9h 10m)
                    </span>
                </div>
                <h3 style="margin: 0 0 8px 0; color: #0f172a; font-size: 16px; font-weight: 600;">
                    Great work today, {emp['first_name']}!
                </h3>
                <p style="margin: 0 0 14px 0; color: #475569; font-size: 13.5px; line-height: 1.5;">
                    You have successfully completed your <b>9 hours and 10 minutes</b> of work today.
                </p>
                <div style="background-color: #f8fafc; border-left: 3px solid #10b981; padding: 10px 14px; border-radius: 0 6px 6px 0; margin-bottom: 16px;">
                    <span style="font-size: 12.5px; color: #334155;">
                        🕒 <b>Clocked In At:</b> {emp['punch_in_display']} &nbsp;|&nbsp; <b>Status:</b> Eligible to Clock Out
                    </span>
                </div>
                <div style="margin-bottom: 14px;">
                    <a href="{DEFAULT_HRMS_URL}" style="font-size: 14px; font-weight: 600; text-decoration: underline;">
                        🏁 Clock Out on HRMS →
                    </a>
                </div>
                <div style="border-top: 1px solid #f1f5f9; padding-top: 10px; font-size: 11px; color: #94a3b8;">
                    ERA • La Esfera HRMS Assistant
                </div>
            </div>
            """

            # Send reminder, record in daily dedup set on success, and throttle API calls
            if send_aicogni_message(emp["email"], html):
                _sent_9hr_reminders.add(emp["cache_key"])
                sent_count += 1
            else:
                failed_count += 1
            time.sleep(1.0)  # Throttling to respect Azure Graph API rate limits

        return {
            "status": "completed",
            "date": str(today),
            "missing_count": len(missing_punchouts),
            "sent_count": sent_count,
            "failed_count": failed_count,
            "employees": [m["name"] for m in missing_punchouts]
        }

    except Exception as e:
        logger.error(f"[ERA] Error in 9h 10m punchout check: {e}")
        return {"status": "error", "error": str(e)}
    finally:
        # Always close the database session
        db.close()


# Backward-compatibility alias for older callers
run_aicogni_9hr_punchout_check = run_aicogni_night_punchout_check
