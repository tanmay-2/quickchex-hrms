# ==============================================================================
# QUICKCHEX HRMS BACKEND - MAIN.PY
# Path: Attendance-portal/backend/app/main.py
# Purpose: FastAPI application entry point configuring lifespan startup/shutdown, database initialization, APScheduler cron jobs, CORS, static uploads, health checks, v1 routers, and legacy compatibility endpoints.
# Connects to: app/api/v1/api.py, all endpoint modules in app/api/v1/endpoints/, app/db/{init_db,session,table_manager,seed}.py, app/core/{dependencies,exceptions,storage}.py, and app/services/*.py.
# Primary Functions:
#   • lifespan(), health_check(), readiness_check()
#   • get_my_regularizations_compat(), submit_regularization_compat(), get_departments_direct()
#   • get_employee_leave_applications(), _compute_category_leave_balances(), get_employee_leave_balance()
#   • apply_for_leave_unified(), approve_leave_unified(), reject_leave_unified()
#   • approve_regularization_root(), reject_regularization_root()
#   • get_employee_comp_off(), get_all_leaves_alias(), get_company_holidays()
#   • get_employee_payslips(), generate_payslips_bulk_api(), get_dashboard_summary_root()
#   • get_announcements_root(), root()
# ==============================================================================

# Import sys so we can configure UTF-8 output streams on Windows hosts.
import sys

# Force UTF-8 encoding on stdout/stderr so emoji startup logs do not crash on Windows consoles.
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:
    pass

# Import FastAPI core types, database session helper, lifespan context manager, CORS, and static file server.
from fastapi import FastAPI, Request, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import get_db
from contextlib import asynccontextmanager
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Import APScheduler classes for running nightly and intra-day Teams/absentee background jobs.
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

# Import the v1 master router, DB startup/seeding utilities, auth dependency, and modular feature routers.
from app.api.v1.api import api_router
from app.db.init_db import init_db
from app.db.seed import seed_data
from app.core.dependencies import get_current_user
from app.api.v1.endpoints.add_emp_api import router as add_emp_router
from app.api.v1.endpoints.attendance_api import router as attendance_router
from app.api.v1.endpoints.employee_api import router as emp_router
from app.api.v1.endpoints.profile_api import router as profile_router
from app.api.v1.endpoints import otp_routes
from app.api.v1.endpoints import admin_api
from app.api.v1.endpoints import manager_api
from app.api.v1.endpoints.tickets_api import router as ticket_api
from app.api.v1.endpoints.policy_api import router as policy_router
from app.api.v1.endpoints import regularization_api
from app.api.v1.endpoints import payroll_api

# Import monthly sheet and leave routers.
from app.api.v1.endpoints.monthly_routes import router as monthly_router
from app.api.v1.endpoints.leave_api import router as leave_router

# Import attendance task router and midnight absent-check job under task_router alias.
from app.api.v1.endpoints.attendance_task import router as task_router, run_daily_absent_check
from app.api.v1.endpoints.work_location_api import router as work_location_router
from app.api.v1.endpoints.calendar_api import router as calendar_router
from app.api.v1.endpoints.notification import router as notification_router
from app.api.v1.endpoints import document_api
from app.api.v1.endpoints import resignation_api
from app.api.v1.endpoints import compoff_api
from app.api.v1.endpoints import chatbot_api
from app.api.v1.endpoints import contract_api
import os


# ------------------------------------------------------------------------------
# SERVER STARTUP AND SHUTDOWN STEPS (lifespan)
# Function: lifespan
# Purpose: Initialize DB schema, create monthly tables, heal historical UTC punch drift, verify core admin roles/columns/policy files, optionally run dev seeding, start APScheduler jobs, and cleanly shut down scheduler on exit.
# Inputs: app (FastAPI application instance).
# Outputs: Async generator yielding during active server lifetime.
# ------------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🔥 Starting application...")
    try:
        # Create core ORM tables in PostgreSQL/SQLite if missing.
        init_db()
        print("✅ Database initialized")

        # Create current and next month dynamic tables (attendance, leave, regularization, tasks).
        from app.db.table_manager import create_monthly_tables
        create_monthly_tables(for_next_month=False)
        create_monthly_tables(for_next_month=True)
        print("✅ Monthly tables verified")

        # Repair any legacy UTC punch-out timestamps into IST working hours and recalculate status.
        try:
            from app.db.session import SessionLocal
            from sqlalchemy import text
            from app.services.attendance_service import safe_parse_datetime, calculate_attendance_status, repair_utc_punch_out
            from datetime import timedelta, date

            with SessionLocal() as db_mig:
                tables_to_check = set(["attendance_2026_10", f"attendance_{date.today().year}_{date.today().month:02d}"])
                for tname in tables_to_check:
                    try:
                        # Fetch completed punch pairs in the target monthly attendance table.
                        rows = db_mig.execute(text(f"""
                            SELECT id, emp_code, date, punch_in_time, punch_out_time, remark, status
                            FROM {tname}
                            WHERE date = '2026-10-19'
                               OR (punch_out_time IS NOT NULL AND punch_in_time IS NOT NULL)
                        """)).mappings().all()
                        for r in rows:
                            row_id = r["id"]
                            emp_code_val = (r["emp_code"] or "").strip().upper()
                            p_in = safe_parse_datetime(r["punch_in_time"])
                            p_out = safe_parse_datetime(r["punch_out_time"])

                            if p_in and p_out:
                                repaired_out = repair_utc_punch_out(p_in, p_out, r["date"])
                                # Update row only if the healed timestamp changed.
                                if repaired_out and repaired_out != p_out:
                                    st_res = calculate_attendance_status(punch_in_time=p_in, punch_out_time=repaired_out, target_date=r["date"])
                                    db_mig.execute(text(f"""
                                        UPDATE {tname}
                                        SET punch_out_time = :out_t,
                                            hours_completed = :hrs,
                                            status = :st
                                        WHERE id = :rid
                                    """), {
                                        "out_t": repaired_out.replace(tzinfo=None),
                                        "hrs": st_res["hours"],
                                        "st": st_res["status"],
                                        "rid": row_id
                                    })
                        db_mig.commit()
                    except Exception as sub_err:
                        db_mig.rollback()
                print("✅ Attendance record healing completed")
        except Exception as mig_err:
            print("Attendance healing note:", mig_err)

        # Ensure primary administrator accounts keep admin role in the legacy profiles table if present.
        try:
            from app.db.session import SessionLocal
            from sqlalchemy import text
            with SessionLocal() as db_role_mig:
                db_role_mig.execute(text("""
                    UPDATE profiles
                    SET role = 'admin'
                    WHERE emp_code IN ('LE252', 'ADM001', 'EMP001')
                       OR email IN ('tanmay.s@laesfera.co', 'admin@laesfera.co', 'tanmay@laesfera.co')
                """))
                db_role_mig.commit()
                print("✅ Core admin role verified in database")
        except Exception as r_err:
            print("Admin role verification note:", r_err)

        # Ensure profile_master has the optional blood_group column for HR records.
        try:
            from app.db.session import SessionLocal
            from sqlalchemy import text
            with SessionLocal() as db_col_mig:
                db_col_mig.execute(text("ALTER TABLE profile_master ADD COLUMN IF NOT EXISTS blood_group VARCHAR(20)"))
                db_col_mig.commit()
                print("✅ profile_master.blood_group column verified")
        except Exception as col_err:
            print("profile_master.blood_group migration note:", col_err)

        # Verify physical PDF/file backing for every Policy row in DB (heals ephemeral disk restarts).
        try:
            from app.db.session import SessionLocal
            from app.models.policy_model import Policy
            from app.services.policy_generator import ensure_policy_file_exists
            with SessionLocal() as db_pols:
                all_pols = db_pols.query(Policy).all()
                for p in all_pols:
                    try:
                        ensure_policy_file_exists(p)
                    except Exception:
                        pass
                print(f"✅ Verified {len(all_pols)} company policy documents on disk")
        except Exception as pol_err:
            print("Policy verification note:", pol_err)

        # Read APP_ENV to guard dangerous demo-seed and recalculation flags against running in production.
        app_env = os.getenv("APP_ENV", "development").strip().lower()

        if os.getenv("SEED_DEMO_DATA", "false").lower() in ("true", "1", "yes"):
            if app_env in {"prod", "production"}:
                raise RuntimeError("SEED_DEMO_DATA cannot be enabled in production.")
            seed_data()
        else:
            print("Demo data seeding is disabled unless SEED_DEMO_DATA is enabled.")

        if os.getenv("RECALCULATE_ATTENDANCE_ON_STARTUP", "false").lower() in ("true", "1", "yes"):
            if app_env in {"prod", "production"}:
                raise RuntimeError("Attendance recalculation must be run as an explicit migration, not at production startup.")
            from app.services.attendance_service import recalculate_database_attendance_records
            recalculate_database_attendance_records()
            print("Development attendance recalculation completed.")

    except Exception as e:
        print("❌ ERROR during startup:", str(e))
        raise e

    # =============================================================
    # AUTOMATED ATTENDANCE SCHEDULER (Teams alerts & Absent check)
    # =============================================================
    # Start IST cron scheduler only when RUN_SCHEDULER is enabled so multi-worker/dev processes don't duplicate alerts.
    run_scheduler = os.getenv("RUN_SCHEDULER", "false").lower() in ("true", "1", "yes")
    scheduler = None
    if run_scheduler:
        try:
            scheduler = BackgroundScheduler(timezone="Asia/Kolkata")

            # 1. Midnight IST (00:00:01): mark employees with no punch/leave as absent.
            scheduler.add_job(run_daily_absent_check, 'cron', hour=0, minute=0, second=1)

            # 2. 11:00 AM IST: send ERA 1-on-1 missing punch-in reminders via AI Cogni/Teams.
            from app.services.aicogni_service import run_aicogni_morning_punch_check, run_aicogni_night_punchout_check
            scheduler.add_job(run_aicogni_morning_punch_check, 'cron', hour=11, minute=0)

            # 3. Every 10 minutes between 2:00 PM and 11:59 PM IST: notify employees who reach 9h 10m since punch-in.
            scheduler.add_job(run_aicogni_night_punchout_check, 'cron', hour='14-23', minute='*/10')

            # 4. Monday 09:30 AM IST: send per-employee last-week missed punch Excel reports (guarded by env flag).
            if os.getenv("ENABLE_WEEKLY_MISSED_PUNCH_MAIL", "false").lower() in ("true", "1", "yes"):
                from app.db.session import SessionLocal as _SchedSessionLocal
                from app.services.weekly_missed_punch_service import send_weekly_missed_punch_emails

                def _run_monday_missed_punch_job():
                    _db = _SchedSessionLocal()
                    try:
                        res = send_weekly_missed_punch_emails(_db)
                        print(f"📧 Weekly missed-punch mail job: sent={len(res['sent'])}, skipped={len(res['skipped'])}, failed={len(res['failed'])}")
                    finally:
                        _db.close()

                scheduler.add_job(_run_monday_missed_punch_job, 'cron', day_of_week='mon', hour=9, minute=30)

            scheduler.start()
            print("⏰ Background Scheduler started (ERA Teams alerts: 11:00 AM missing punch-in + Dynamic 9h 10m completion + Midnight Absent check)")
        except Exception as sch_err:
            print(f"⚠️ Scheduler startup note: {sch_err}")
    else:
        print("ℹ️ Background Scheduler disabled via RUN_SCHEDULER environment variable")

    print("🚀 Application started successfully")
    yield

    # Stop background scheduler cleanly when FastAPI receives shutdown signal.
    if scheduler:
        print("🛑 Shutting down Background Scheduler")
        scheduler.shutdown()
    print("🛑 Application shutdown complete")


# ------------------------------------------------------------------------------
# FASTAPI APPLICATION INSTANTIATION
# ------------------------------------------------------------------------------
app = FastAPI(
    title="Quickchex HRMS API",
    version="1.0.0",
    lifespan=lifespan
)

# Register centralized exception handlers & rotating error file logger from app/core/exceptions.py.
from app.core.exceptions import register_exception_handlers
register_exception_handlers(app)

# Ensure UPLOAD_ROOT folder exists and expose uploaded files at /uploads.
from app.core.storage import UPLOAD_ROOT
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_ROOT)), name="uploads")

# Configure CORS allowed origins from defaults plus CORS_ORIGINS / CORS_ALLOW_LAN env vars.
cors_env = os.getenv("CORS_ORIGINS", "")
allowed_env_origins = [o.strip().rstrip("/") for o in cors_env.split(",") if o.strip()]

frontend_url_env = os.getenv("FRONTEND_URL", "https://lahrms.laesfera.co:8200").strip().rstrip("/")
default_origins = [
    frontend_url_env,
    "https://lahrms.laesfera.co:8200",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5175",
    "http://127.0.0.1:5175",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

# Deduplicate exact origin strings while preserving order.
all_allowed_origins = list(dict.fromkeys([o.rstrip("/") for o in default_origins] + allowed_env_origins))
allow_lan_origins = os.getenv("CORS_ALLOW_LAN", "true").strip().lower() in ("true", "1", "yes")

# Convert wildcard '*' into a broad HTTP(S) origin regex because allow_credentials=True forbids literal '*'.
if "*" in all_allowed_origins:
    all_allowed_origins = [o for o in all_allowed_origins if o != "*"]
    local_network_origin_regex = r"^https?://.*$"
else:
    # Allow private LAN IPs and localhost ports when CORS_ALLOW_LAN is enabled.
    local_network_origin_regex = (
        r"^https?://(?:localhost|127(?:\.\d{1,3}){3}|10(?:\.\d{1,3}){3}|"
        r"192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})(?::\d{1,5})?$"
        if allow_lan_origins else None
    )

# Attach CORS middleware and GZip response compression (for payloads >= 1 KB).
app.add_middleware(
    CORSMiddleware,
    allow_origins=all_allowed_origins,
    allow_origin_regex=local_network_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1000)





# =============================================================
# HEALTH AND READINESS CHECKS
# =============================================================

# Function: health_check
# Purpose: Liveness endpoint confirming the API server process is up.
# Inputs: None.
# Outputs: Static JSON status dictionary.
@app.get("/health", tags=["Health"])
@app.get("/api/v1/health", tags=["Health"])
def health_check():
    """Liveness check indicating the FastAPI application process is up."""
    return {
        "status": "ok",
        "service": "Quickchex HRMS API",
        "version": "1.0.0"
    }


# Function: readiness_check
# Purpose: Execute SELECT 1 against the active database to confirm DB connectivity.
# Inputs: db (SQLAlchemy Session).
# Outputs: JSON object showing DB dialect and connection status, or 503 on failure.
@app.get("/ready", tags=["Health"])
@app.get("/api/v1/ready", tags=["Health"])
def readiness_check(db: Session = Depends(get_db)):
    """Readiness check validating the database connection."""
    try:
        from sqlalchemy import text
        db.execute(text("SELECT 1"))
        dialect = getattr(db.bind, 'dialect', None)
        dialect_name = dialect.name if dialect else 'database'
        return {
            "status": "ready",
            "database": dialect_name,
            "connected": True
        }
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Database readiness check failed: {str(exc)}"
        )


# =============================================================
# CANONICAL ROUTER REGISTRATION
# =============================================================

# 1. Mount unified v1 router under both /api/v1 and /api prefixes.
app.include_router(api_router, prefix="/api/v1")
app.include_router(api_router, prefix="/api")

# 2. Legacy compatibility mounts for clients calling feature routes without /api/v1.
app.include_router(profile_router)
app.include_router(attendance_router)
app.include_router(admin_api.router)
app.include_router(manager_api.router)
app.include_router(add_emp_router)
app.include_router(emp_router)
app.include_router(work_location_router)
app.include_router(policy_router)
app.include_router(regularization_api.router)
app.include_router(leave_router, prefix="/leaves")
app.include_router(payroll_api.router)
app.include_router(calendar_router, prefix="/api/v1")
app.include_router(notification_router)
app.include_router(document_api.router, prefix="/documents")
app.include_router(resignation_api.router)
app.include_router(compoff_api.router)
app.include_router(contract_api.router)
app.include_router(chatbot_api.router)
app.include_router(chatbot_api.router, prefix="/api")


# =============================================================
# BACKWARD-COMPATIBILITY ALIAS ENDPOINTS
# =============================================================

# Function: get_my_regularizations_compat
# Purpose: Fetch the caller's regularization requests via legacy /attendance/regularization path.
# Inputs: request (Request), db (Session).
# Outputs: List of regularization records for resolved emp_code.
@app.get("/attendance/regularization")
@app.get("/api/v1/attendance/regularization")
def get_my_regularizations_compat(request: Request, db: Session = Depends(get_db)):
    """Employee: fetch my regularization requests (backward-compat alias for /attendance/regularization)."""
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    from app.services import regularization_service
    # Resolve employee code from token/headers, defaulting to EMP001 for unauthenticated local fallback.
    emp_code = _resolve_emp_code(request, db) or "EMP001"
    return regularization_service.get_my_regularizations(db, emp_code)


# Function: submit_regularization_compat
# Purpose: Forward legacy POST regularization submissions to apply_regularization handler.
# Inputs: request (Request), db (Session).
# Outputs: Delegated JSON response from regularization_api.apply_regularization.
@app.post("/attendance/regularization")
@app.post("/api/v1/attendance/regularization")
async def submit_regularization_compat(request: Request, db: Session = Depends(get_db)):
    """Employee: submit a regularization request (backward-compat alias for /attendance/regularization)."""
    from app.api.v1.endpoints.regularization_api import apply_regularization
    return await apply_regularization(request=request, db=db)


# Function: get_departments_direct
# Purpose: Expose department list at root /departments and /api/v1/departments.
# Inputs: db (Session).
# Outputs: Department list from admin_api.get_all_departments.
@app.get("/departments", tags=["Departments"])
@app.get("/api/v1/departments", tags=["Departments"])
def get_departments_direct(db: Session = Depends(get_db)):
    return admin_api.get_all_departments(db)


# Function: get_employee_leave_applications
# Purpose: Return all leave requests for admin/manager callers or filter by resolved employee code.
# Inputs: request (Request), db (Session).
# Outputs: List of leave request dictionaries.
@app.get("/leave/applications")
@app.get("/api/leave/applications")
@app.get("/api/v1/leave/applications")
def get_employee_leave_applications(request: Request, db: Session = Depends(get_db)):
    from app.services.leave_service import get_all_leaves_admin
    all_leaves = get_all_leaves_admin(db)

    # 1. Explicit query parameter ?all=true or ?admin=true returns full list directly.
    if request.query_params.get("all") == "true" or request.query_params.get("admin") == "true":
        return all_leaves

    # 2. Extract employee code and role from headers or Bearer JWT payload.
    role = (request.headers.get("x-role") or "").lower()
    auth_header = request.headers.get("authorization", "")
    emp_code = request.headers.get("x-emp-code") or request.headers.get("x-employee-id")

    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        try:
            from jose import jwt
            from app.core.dependencies import SECRET_KEY, ALGORITHM
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            emp_code = payload.get("emp_code") or emp_code
            role = (payload.get("role") or role).lower()
        except Exception:
            pass

    # 3. Admins, managers, and ADM* accounts receive all leave applications.
    if "admin" in role or "manager" in role or (emp_code and emp_code.upper().startswith("ADM")):
        return all_leaves

    # 4. Filter leave applications to match the specific employee code when identified.
    if emp_code:
        filtered = [l for l in all_leaves if (l.get("emp_code") or "").upper() == emp_code.upper() or (l.get("code") or "").upper() == emp_code.upper()]
        return filtered

    return all_leaves






# ------------------------------------------------------------------------------
# HELPER: _compute_category_leave_balances
# Purpose: Split total allowed/used leaves into Casual (up to 10), Sick (up to 8), and Optional Holiday buckets.
# Inputs: db (Session), emp_code (str), allowed (float annual quota), total_used (float used total).
# Outputs: Dictionary with per-category totals/used/available plus totalAvailable, allowed, and used.
# ------------------------------------------------------------------------------
def _compute_category_leave_balances(db: Session, emp_code: str, allowed: float, total_used: float):
    # Cap casual at 10 days, sick at 8 days, and allocate any remainder to optional leave.
    casual_total = 10.0 if allowed >= 10 else allowed
    sick_total = 8.0 if allowed >= 18 else max(0.0, allowed - casual_total)
    optional_total = max(0.0, allowed - casual_total - sick_total)

    sick_used = 0.0
    casual_used = 0.0
    optional_used = 0.0

    # Sum approved leave days per category from leave records for this employee.
    if emp_code:
        try:
            from app.services.leave_service import get_all_leaves_admin
            all_leaves = get_all_leaves_admin(db)
            emp_clean = str(emp_code).strip().upper()
            for l in all_leaves:
                if str(l.get("emp_code") or "").strip().upper() != emp_clean:
                    continue
                st = str(l.get("overall_status") or l.get("status") or "").upper()
                if st != "APPROVED":
                    continue
                cat = str(l.get("category") or "").strip().lower()
                try:
                    days_val = float(l.get("total_days") or 1.0)
                except Exception:
                    days_val = 1.0

                if "sick" in cat:
                    sick_used += days_val
                elif "optional" in cat or "privilege" in cat or "holiday" in cat:
                    optional_used += days_val
                elif "without pay" in cat or "lwp" in cat:
                    # Leave Without Pay does not deduct from paid leave balances.
                    pass
                else:
                    casual_used += days_val
        except Exception:
            pass

    # If no category-specific approved leaves exist but total_used > 0, distribute sequentially across buckets.
    calculated_sum = sick_used + casual_used + optional_used
    if calculated_sum == 0.0 and total_used > 0.0:
        casual_used = min(total_used, casual_total)
        rem = max(0.0, total_used - casual_used)
        sick_used = min(rem, sick_total)
        rem2 = max(0.0, rem - sick_used)
        optional_used = min(rem2, optional_total)
    else:
        total_used = max(total_used, calculated_sum)

    # Clamp each category's used days to its bucket allowance.
    casual_used = min(casual_used, casual_total)
    sick_used = min(sick_used, sick_total)
    optional_used = min(optional_used, optional_total)

    actual_used = casual_used + sick_used + optional_used
    avail = max(0.0, allowed - actual_used)

    # Return response payload formatted for both web and mobile leave cards.
    return {
        "casualLeave": {"total": casual_total, "used": casual_used, "available": max(0.0, casual_total - casual_used), "pending": 0},
        "sickLeave": {"total": sick_total, "used": sick_used, "available": max(0.0, sick_total - sick_used), "pending": 0},
        "optionalHoliday": {"total": optional_total, "used": optional_used, "available": max(0.0, optional_total - optional_used), "pending": 0},
        "casual": {"total": casual_total, "used": casual_used, "available": max(0.0, casual_total - casual_used)},
        "sick": {"total": sick_total, "used": sick_used, "available": max(0.0, sick_total - sick_used)},
        "optional": {"total": optional_total, "used": optional_used, "available": max(0.0, optional_total - optional_used)},
        "earned": {"total": 0.0, "used": 0.0, "available": 0.0},
        "compOff": {"total": 0.0, "used": 0.0, "available": 0.0},
        "totalAvailable": avail,
        "allowed": allowed,
        "used": actual_used
    }


# Function: get_employee_leave_balance
# Purpose: Load or auto-create an employee's LeaveBalance row and compute category balances.
# Inputs: request (Request), db (Session).
# Outputs: Category balance breakdown from _compute_category_leave_balances.
@app.get("/leave/balance")
@app.get("/api/leave/balance")
@app.get("/api/v1/leave/balance")
@app.get("/leave/stats")
@app.get("/api/leave/stats")
@app.get("/api/v1/leave/stats")
def get_employee_leave_balance(request: Request, db: Session = Depends(get_db)):
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    emp_code = _resolve_emp_code(request, db)
    from app.models.leave import LeaveBalance
    bal = None
    if emp_code:
        bal = db.query(LeaveBalance).filter(LeaveBalance.emp_code == emp_code).first()
        # Create a default 21-day annual LeaveBalance row if none exists yet.
        if not bal:
            try:
                bal = LeaveBalance(emp_code=emp_code, allowed_leaves=21.0, used_leaves=0.0)
                db.add(bal)
                db.commit()
                db.refresh(bal)
            except Exception:
                db.rollback()
                bal = None

    allowed = float(bal.allowed_leaves) if bal and bal.allowed_leaves is not None else 21.0
    used = float(bal.used_leaves) if bal and bal.used_leaves is not None else 0.0
    if allowed <= 0:
        allowed = 21.0

    return _compute_category_leave_balances(db, emp_code, allowed, used)


# Function: apply_for_leave_unified
# Purpose: Unified compatibility endpoint allowing web and mobile clients to apply for leave across legacy paths.
# Inputs: request (Request JSON payload), db (Session).
# Outputs: Created leave application payload wrapped with status and message.
@app.post("/leave/apply")
@app.post("/api/leave/apply")
@app.post("/api/v1/leave/apply")
@app.post("/leaves/apply")
@app.post("/api/v1/leaves/apply")
async def apply_for_leave_unified(request: Request, db: Session = Depends(get_db)):
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    from app.services import leave_service

    try:
        data = await request.json()
    except Exception:
        data = {}

    emp_code = data.get("emp_code") or _resolve_emp_code(request, db, data) or "EMP001"

    try:
        created = leave_service.create_leave_request(db, data, emp_code)
        return {
            "status": "success",
            "message": "Leave application submitted successfully",
            "data": created,
            **created
        }
    except Exception as e:
        db.rollback()
        print("Apply leave error in unified endpoint:", e)
        raise HTTPException(status_code=500, detail=str(e))


# Function: approve_leave_unified
# Purpose: Approve a leave request at the admin action level across both PUT and POST compatibility URLs.
# Inputs: leave_id (int), request (Request optional JSON body with comment/remarks), db (Session).
# Outputs: Updated leave record with approval confirmation message, or 404/400 on error.
@app.put("/leave/{leave_id}/approve")
@app.put("/api/leave/{leave_id}/approve")
@app.put("/api/v1/leave/{leave_id}/approve")
@app.put("/leaves/{leave_id}/approve")
@app.put("/api/v1/leaves/{leave_id}/approve")
@app.post("/leave/{leave_id}/approve")
@app.post("/api/leave/{leave_id}/approve")
@app.post("/api/v1/leave/{leave_id}/approve")
@app.post("/leaves/{leave_id}/approve")
@app.post("/api/v1/leaves/{leave_id}/approve")
async def approve_leave_unified(leave_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services import leave_service
    comment = "Approved by Admin"
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or comment
    except Exception:
        pass

    try:
        result = leave_service.admin_action_leave(db, leave_id, "Approved", comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {"status": "success", "message": "Leave application approved successfully.", "data": result, **result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


# Function: reject_leave_unified
# Purpose: Reject a leave request with an optional reason/comment across both PUT and POST compatibility URLs.
# Inputs: leave_id (int), request (Request optional JSON body), db (Session).
# Outputs: Updated leave record with rejection status, or 404/400 on error.
@app.put("/leave/{leave_id}/reject")
@app.put("/api/leave/{leave_id}/reject")
@app.put("/api/v1/leave/{leave_id}/reject")
@app.put("/leaves/{leave_id}/reject")
@app.put("/api/v1/leaves/{leave_id}/reject")
@app.post("/leave/{leave_id}/reject")
@app.post("/api/leave/{leave_id}/reject")
@app.post("/api/v1/leave/{leave_id}/reject")
@app.post("/leaves/{leave_id}/reject")
@app.post("/api/v1/leaves/{leave_id}/reject")
async def reject_leave_unified(leave_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services import leave_service
    comment = "Rejected by Admin"
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("reason") or body.get("remarks") or comment
    except Exception:
        pass

    try:
        result = leave_service.admin_action_leave(db, leave_id, "Rejected", comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {"status": "success", "message": "Request rejected successfully.", "data": result, **result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


# Function: approve_regularization_root
# Purpose: Approve an attendance regularization request and sync updated punch times into the attendance table.
# Inputs: req_id (int), request (Request), db (Session).
# Outputs: Updated regularization payload, or 404/400 on error.
@app.put("/regularization/{req_id}/approve")
@app.put("/api/v1/regularization/{req_id}/approve")
@app.put("/attendance/regularization/{req_id}/approve")
@app.put("/api/v1/attendance/regularization/{req_id}/approve")
@app.post("/regularization/{req_id}/approve")
@app.post("/api/v1/regularization/{req_id}/approve")
@app.post("/attendance/regularization/{req_id}/approve")
@app.post("/api/v1/attendance/regularization/{req_id}/approve")
async def approve_regularization_root(req_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services import regularization_service
    from app.api.v1.endpoints.regularization_api import _resolve_admin_user
    comment = "Approved by Admin"
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or comment
    except Exception:
        pass

    admin_name = _resolve_admin_user(request, db)
    try:
        res = regularization_service.admin_action_request(db, req_id, "Approved", comment=comment, admin_name=admin_name)
        if not res:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {"status": "success", "message": "Regularization request approved and attendance synchronized.", "data": res, **res}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


# Function: reject_regularization_root
# Purpose: Reject an attendance regularization request across PUT/POST legacy and v1 routes.
# Inputs: req_id (int), request (Request), db (Session).
# Outputs: Updated regularization record, or 404/400 on error.
@app.put("/regularization/{req_id}/reject")
@app.put("/api/v1/regularization/{req_id}/reject")
@app.put("/attendance/regularization/{req_id}/reject")
@app.put("/api/v1/attendance/regularization/{req_id}/reject")
@app.post("/regularization/{req_id}/reject")
@app.post("/api/v1/regularization/{req_id}/reject")
@app.post("/attendance/regularization/{req_id}/reject")
@app.post("/api/v1/attendance/regularization/{req_id}/reject")
async def reject_regularization_root(req_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services import regularization_service
    from app.api.v1.endpoints.regularization_api import _resolve_admin_user
    comment = "Rejected by Admin"
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("reason") or body.get("remarks") or comment
    except Exception:
        pass

    admin_name = _resolve_admin_user(request, db)
    try:
        res = regularization_service.admin_action_request(db, req_id, "Rejected", comment=comment, admin_name=admin_name)
        if not res:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {"status": "success", "message": "Request rejected successfully.", "data": res, **res}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


# Function: get_employee_comp_off
# Purpose: Forward legacy comp-off requests to compoff_api.get_comp_offs.
# Inputs: db (Session).
# Outputs: List of compensatory off records.
@app.get("/leave/comp-off", tags=["Comp Offs"])
@app.get("/api/v1/leave/comp-off", tags=["Comp Offs"])
def get_employee_comp_off(db: Session = Depends(get_db)):
    from app.api.v1.endpoints.compoff_api import get_comp_offs
    return get_comp_offs(db)


# Function: get_all_leaves_alias
# Purpose: Return all leave requests via root /leave/all aliases.
# Inputs: db (Session).
# Outputs: List of leave applications from leave_service.
@app.get("/leave/all", tags=["Leaves"])
@app.get("/api/leave/all", tags=["Leaves"])
@app.get("/api/v1/leave/all", tags=["Leaves"])
def get_all_leaves_alias(db: Session = Depends(get_db)):
    from app.services.leave_service import get_all_leaves_admin
    return get_all_leaves_admin(db)


# Function: get_company_holidays
# Purpose: Combine active holidays from Holiday table and Excel-imported OrganizationCalendar entries, falling back to static 2026 Indian holidays if DB is empty.
# Inputs: db (Session).
# Outputs: Sorted list of holiday dictionaries formatted for UI display.
@app.get("/leave/holidays", tags=["Holidays"])
@app.get("/api/leave/holidays", tags=["Holidays"])
@app.get("/api/v1/leave/holidays", tags=["Holidays"])
@app.get("/api/v1/holidays", tags=["Holidays"])
def get_company_holidays(db: Session = Depends(get_db)):
    from app.models.leave import Holiday
    from sqlalchemy import text as _text

    # Open a manual DB session if called directly without FastAPI Depends injection.
    session_to_close = None
    if not isinstance(db, Session):
        from app.db.session import SessionLocal
        db = SessionLocal()
        session_to_close = db

    try:
        result = []

        # 1. Load active holidays managed in the Holiday table.
        db_holidays = db.query(Holiday).filter(Holiday.status == "Active").order_by(Holiday.holiday_date.asc()).all()
        seen_dates = set()
        for h in db_holidays:
            d_iso = h.holiday_date.isoformat() if h.holiday_date else None
            if d_iso:
                seen_dates.add(d_iso)
            result.append({
                "id": h.id,
                "name": h.name,
                "date": h.holiday_date.strftime("%d %b %Y") if h.holiday_date else "",
                "isoDate": d_iso or "",
                "day": h.day_of_week or (h.holiday_date.strftime("%A") if h.holiday_date else ""),
                "type": h.type or "Gazetted"
            })

        # 2. Merge OrganizationCalendar HOLIDAY rows imported via Excel without duplicating seen dates.
        try:
            cal_rows = db.execute(_text(
                "SELECT date, holiday_name FROM organization_calendar WHERE status = 'HOLIDAY' ORDER BY date ASC"
            )).mappings().all()
            for row in cal_rows:
                d_iso = row["date"].isoformat() if hasattr(row["date"], "isoformat") else str(row["date"])
                if d_iso in seen_dates:
                    continue  # already represented by the legacy table
                seen_dates.add(d_iso)
                d_obj = row["date"]
                name = row["holiday_name"] or "Holiday"
                result.append({
                    "id": f"cal-{d_iso}",
                    "name": name,
                    "date": d_obj.strftime("%d %b %Y") if hasattr(d_obj, "strftime") else d_iso,
                    "isoDate": d_iso,
                    "day": d_obj.strftime("%A") if hasattr(d_obj, "strftime") else "",
                    "type": "Gazetted"
                })
        except Exception:
            pass

        # 3. Include 4th Saturdays for current and next year as Company Holidays (unless already listed).
        try:
            import calendar as _cal
            from datetime import date as _date
            cur_y = _date.today().year
            for yr in (cur_y, cur_y + 1):
                for mo in range(1, 13):
                    days_in_m = _cal.monthrange(yr, mo)[1]
                    for day_num in range(22, min(29, days_in_m + 1)):
                        d_obj = _date(yr, mo, day_num)
                        if d_obj.weekday() == 5:
                            d_iso = d_obj.isoformat()
                            if d_iso not in seen_dates:
                                seen_dates.add(d_iso)
                                result.append({
                                    "id": f"4th-sat-{d_iso}",
                                    "name": "4th Saturday",
                                    "date": d_obj.strftime("%d %b %Y"),
                                    "isoDate": d_iso,
                                    "day": "Saturday",
                                    "type": "Company Holiday"
                                })
                            break
            result.sort(key=lambda x: x.get("isoDate") or "")
        except Exception:
            pass

        if result:
            return result

    except Exception as e:
        db.rollback()
    finally:
        if session_to_close:
            session_to_close.close()

    # Static fallback list used only when neither DB source has holiday entries.
    return [
        {"id": 1, "name": "Republic Day", "date": "26 Jan 2026", "day": "Monday", "type": "National"},
        {"id": 2, "name": "Holi", "date": "14 Mar 2026", "day": "Saturday", "type": "Gazetted"},
        {"id": 3, "name": "Independence Day", "date": "15 Aug 2026", "day": "Saturday", "type": "National"},
        {"id": 4, "name": "Gandhi Jayanti", "date": "02 Oct 2026", "day": "Friday", "type": "National"},
        {"id": 5, "name": "Diwali", "date": "08 Nov 2026", "day": "Sunday", "type": "Gazetted"},
        {"id": 6, "name": "Christmas", "date": "25 Dec 2026", "day": "Friday", "type": "Gazetted"}
    ]









# Function: get_employee_payslips
# Purpose: Resolve target emp_code from query/token/headers and return annual payslip records.
# Inputs: request (Request), emp_code (optional str), financial_year (str), db (Session).
# Outputs: Payslip summary dictionary from payroll_service.get_employee_payslip_data.
@app.get("/payslips")
@app.get("/api/payslips")
@app.get("/api/v1/payslips")
def get_employee_payslips(
    request: Request = None,
    emp_code: str = None,
    financial_year: str = "2026-2027",
    db: Session = Depends(get_db)
):
    from app.api.v1.endpoints.attendance_api import _resolve_emp_code
    from app.services.payroll_service import get_employee_payslip_data

    # Prefer explicit emp_code param, otherwise inspect token/headers or fall back to first Profile row.
    target_code = emp_code
    if not target_code and request:
        try:
            target_code = _resolve_emp_code(request, db)
        except Exception:
            target_code = None

    if not target_code and request:
        target_code = (
            request.headers.get("x-emp-code")
            or request.headers.get("x-employee-id")
            or request.headers.get("emp_code")
        )

    if not target_code:
        from app.models.profile_model import Profile
        first_user = db.query(Profile).first()
        target_code = first_user.emp_code if first_user else "LE250"

    data = get_employee_payslip_data(db, emp_code=target_code, financial_year=financial_year)
    return data


# Function: generate_payslips_bulk_api
# Purpose: Generate payslips for one employee from provided gross salary or annual CTC inputs.
# Inputs: request (Request JSON payload), db (Session).
# Outputs: Status JSON summarizing generated payslips, or error message if emp_code is missing.
@app.post("/payslips/generate-auto")
@app.post("/api/payslips/generate-auto")
@app.post("/api/v1/payslips/generate-auto")
async def generate_payslips_bulk_api(
    request: Request,
    db: Session = Depends(get_db)
):
    from app.services.payroll_service import generate_payslips_for_employee
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    emp_code = payload.get("emp_code")
    name = payload.get("name") or payload.get("employee_name") or ""
    gross = payload.get("monthly_gross") or payload.get("salary") or payload.get("gross_earnings") or None
    ctc = payload.get("annual_ctc") or payload.get("ctc") or None
    role = payload.get("role") or payload.get("designation") or ""

    if not emp_code:
        return {"status": "error", "message": "emp_code is required"}

    calc = generate_payslips_for_employee(
        db=db,
        emp_code=emp_code,
        employee_name=name,
        monthly_gross=gross,
        annual_ctc=ctc,
        role=role
    )
    return {"status": "success", "emp_code": emp_code, "summary": calc}


def _build_employee_feeds(db: Session, ref_date) -> list:
    """Build current-month work anniversary and birthday feed items for active employees."""
    import calendar
    from datetime import date as _date, datetime as _dt
    from app.models.profile_model import Profile
    from app.services.attendance_service import safe_parse_date

    def _to_date(val):
        if val is None:
            return None
        if isinstance(val, _dt):
            return val.date()
        if isinstance(val, _date):
            return val
        return safe_parse_date(val)

    inactive_statuses = {"terminated", "resigned", "inactive", "exited"}
    rows = db.query(
        Profile.emp_code,
        Profile.first_name,
        Profile.middle_name,
        Profile.last_name,
        Profile.gender,
        Profile.dob,
        Profile.emp_join_date,
        Profile.employment_status,
        Profile.designation,
        Profile.department,
        Profile.profile_image,
    ).all()

    feeds = []
    days_in_month = calendar.monthrange(ref_date.year, ref_date.month)[1]

    def _timing_meta(event_day: int):
        event_date = _date(ref_date.year, ref_date.month, event_day)
        short_date = event_date.strftime("%d %b")
        full_date = event_date.strftime("%d %b %Y")
        if event_day == ref_date.day:
            return "today", "Today", short_date, full_date
        if event_day > ref_date.day:
            return "upcoming", "Upcoming", short_date, full_date
        return "past", "Earlier this month", short_date, full_date

    for row in rows:
        status_norm = str(row.employment_status or "").strip().lower()
        if status_norm in inactive_statuses:
            continue

        emp_code = str(row.emp_code or "").strip()
        if not emp_code:
            continue

        first = str(row.first_name or "").strip()
        middle = str(row.middle_name or "").strip()
        last = str(row.last_name or "").strip()
        if "@" in first:
            first = ""
        if "@" in middle:
            middle = ""
        if "@" in last:
            last = ""

        if first and last and first.lower() == last.lower() and not middle:
            name_parts = [first]
        else:
            raw_tokens = " ".join(p for p in (first, middle, last) if p).split()
            name_parts = []
            for tok in raw_tokens:
                if not name_parts or name_parts[-1].lower() != tok.lower():
                    name_parts.append(tok)

        full_name = " ".join(name_parts).strip()
        if not full_name:
            continue

        if first and last:
            initials = f"{first[0]}{last[0]}".upper()
        elif len(name_parts) >= 2:
            initials = f"{name_parts[0][0]}{name_parts[-1][0]}".upper()
        else:
            initials = full_name[:2].upper()

        g_norm = str(row.gender or "").strip().lower()
        if g_norm.startswith("f") or g_norm in ("woman", "ms", "mrs"):
            pronoun = "her"
        elif g_norm.startswith("m") or g_norm in ("man", "mr"):
            pronoun = "him"
        else:
            pronoun = "them"

        img_url = None
        if row.profile_image:
            cleaned = str(row.profile_image).replace("\\", "/").lstrip("/")
            if cleaned:
                img_url = f"/{cleaned}"

        join_d = _to_date(row.emp_join_date)
        if join_d and join_d.month == ref_date.month:
            years = ref_date.year - join_d.year
            if years >= 1:
                event_day = min(join_d.day, days_in_month)
                timing, timing_label, short_date, full_date = _timing_meta(event_day)
                year_label = "1 Year" if years == 1 else f"{years} Years"
                if timing == "today":
                    msg = f"{full_name}'s {year_label} Work Anniversary! Congratulate {pronoun}!"
                elif timing == "upcoming":
                    msg = f"{full_name}'s {year_label} Work Anniversary is on {short_date}! Congratulate {pronoun}!"
                else:
                    msg = f"{full_name} completed {year_label} on {short_date}! Congratulate {pronoun}!"
                feeds.append({
                    "id": f"anniv-{emp_code}-{ref_date.year}-{ref_date.month:02d}-{event_day:02d}",
                    "type": "anniversary",
                    "timing": timing,
                    "timing_label": timing_label,
                    "day": event_day,
                    "emp_code": emp_code,
                    "name": full_name,
                    "initials": initials,
                    "designation": row.designation or "",
                    "department": row.department or "",
                    "profile_image": img_url,
                    "years": years,
                    "date": full_date,
                    "short_date": short_date,
                    "message": msg,
                })

        dob_d = _to_date(row.dob)
        if dob_d and dob_d.month == ref_date.month and ref_date.year > dob_d.year:
            event_day = min(dob_d.day, days_in_month)
            timing, timing_label, short_date, full_date = _timing_meta(event_day)
            if timing == "today":
                msg = f"Today is {full_name}'s Birthday! Wish {pronoun}!"
            elif timing == "upcoming":
                msg = f"{full_name}'s Birthday is on {short_date}! Wish {pronoun}!"
            else:
                msg = f"{full_name}'s Birthday was on {short_date}! Wish {pronoun}!"
            feeds.append({
                "id": f"bday-{emp_code}-{ref_date.year}-{ref_date.month:02d}-{event_day:02d}",
                "type": "birthday",
                "timing": timing,
                "timing_label": timing_label,
                "day": event_day,
                "emp_code": emp_code,
                "name": full_name,
                "initials": initials,
                "designation": row.designation or "",
                "department": row.department or "",
                "profile_image": img_url,
                "years": None,
                "date": full_date,
                "short_date": short_date,
                "message": msg,
            })

    def _sort_key(item):
        t = item["timing"]
        if t == "today":
            return (0, item["day"], 0 if item["type"] == "anniversary" else 1, item["name"].lower())
        if t == "upcoming":
            return (1, item["day"], 0 if item["type"] == "anniversary" else 1, item["name"].lower())
        return (2, -item["day"], 0 if item["type"] == "anniversary" else 1, item["name"].lower())

    feeds.sort(key=_sort_key)
    return feeds


# ------------------------------------------------------------------------------
# DASHBOARD SUMMARY ENDPOINT (/dashboard/summary)
# Function: get_dashboard_summary_root
# Purpose: Build consolidated employee dashboard payload (profile card, KPI stats, last 10 punches for current month, and recent leave requests/balances).
# Inputs: current_user (authenticated Profile via get_current_user), db (Session).
# Outputs: Dashboard summary JSON dictionary.
# ------------------------------------------------------------------------------
@app.get("/dashboard/summary")
@app.get("/api/dashboard/summary")
@app.get("/api/v1/dashboard/summary")
def get_dashboard_summary_root(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from datetime import date, datetime, timedelta, timezone
    from sqlalchemy import text
    from app.models.leave import LeaveBalance

    user = current_user
    effective_code = str(user.emp_code or "").strip()
    if not effective_code:
        raise HTTPException(status_code=401, detail="Authenticated user has no employee code.")

    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    today = ist_now.date()
    table_name = f"attendance_{today.year}_{today.month:02d}"

    recent = []
    today_hours = "0h 00m"
    month_present = 0
    month_tracked = 0
    name_str = f"{user.first_name or ''} {user.last_name or ''}".strip() if user else "Employee"
    user_email = user.email if user else ""
    user_contact = user.mobile_no if user else ""

    # Query recent attendance punches from the current month's dynamic table.
    try:
        q = text(f"""

            SELECT date, punch_in_time, punch_out_time, punch_in_location, punch_out_location,

                   punch_in_latitude, punch_in_longitude, punch_in_accuracy,

                   punch_out_latitude, punch_out_longitude, punch_out_accuracy,

                   punch_in_image, punch_out_image,

                   hours_completed, status, remark 

            FROM {table_name} 

            WHERE emp_code = :code 

            ORDER BY date DESC, punch_in_time DESC LIMIT 10

        """)
        rows = db.execute(q, {"code": effective_code}).mappings().all()
        from app.services.attendance_service import (
            calculate_attendance_status,
            safe_parse_datetime,
            safe_parse_date,
            safe_format_time,
            safe_format_date,
            safe_calc_hours
        )
        # Format each attendance row and accumulate present/tracked counters.
        for r in rows:
            in_time_val = r["punch_in_time"]
            out_time_val = r["punch_out_time"]
            in_dt = safe_parse_datetime(in_time_val)
            out_dt = safe_parse_datetime(out_time_val)
            d_val = safe_parse_date(r["date"]) or today

            in_t = safe_format_time(in_time_val, "—")
            out_t = safe_format_time(out_time_val, "—")
            h_val = float(r["hours_completed"] or 0)
            if h_val == 0 and in_dt:
                h_val = safe_calc_hours(in_dt, out_dt, d_val)

            is_fourth_sat = (d_val.weekday() == 5 and 22 <= d_val.day <= 28)
            status_info = calculate_attendance_status(
                punch_in_time=in_dt,
                punch_out_time=out_dt,
                hours_completed=h_val,
                target_date=d_val,
                is_holiday=is_fourth_sat,
                holiday_name="4th Saturday" if is_fourth_sat else None,
                is_sunday=(d_val.weekday() == 6),
                status_override=r["status"]
            )
            st = status_info["status"]
            h_str = status_info["total_hours"]
            h_val = status_info["hours"]
            
            if d_val == today:
                today_hours = h_str if (in_dt and (out_dt or d_val == today)) else "0h 00m"

            if st == "Present":
                month_present += 1.0
            elif st == "Half Day":
                month_present += 0.5
            elif st in ("In Progress", "Punched In"):
                month_present += 1.0
            month_tracked += 1

            loc = r["punch_in_location"] or r["punch_out_location"] or ""
            recent.append({
                "emp_code": effective_code,
                "employee_code": effective_code,
                "name": name_str or "Employee",
                "employee_name": name_str or "Employee",
                "email": user_email,
                "contact": user_contact,
                "date": safe_format_date(r["date"], "%d %b %Y"),
                "isoDate": d_val.isoformat() if d_val else "",
                "checkIn": in_t,
                "checkOut": out_t,
                "punch_in_time": in_dt.isoformat() if in_dt else None,
                "punch_out_time": out_dt.isoformat() if out_dt else None,
                "hours": h_str if (in_dt and (out_dt or d_val == today)) else "—",
                "hours_completed": h_val,
                "total_minutes": status_info["total_minutes"],
                "total_hours": h_str,
                "working_hours": h_str,
                "status": st,
                "attendance_status": st,
                "location": loc,
                "punch_in_location": r["punch_in_location"] or loc,
                "punch_out_location": r["punch_out_location"],
                "punch_in_latitude": r.get("punch_in_latitude"),
                "punch_in_longitude": r.get("punch_in_longitude"),
                "punch_in_accuracy": r.get("punch_in_accuracy"),
                "punch_out_latitude": r.get("punch_out_latitude"),
                "punch_out_longitude": r.get("punch_out_longitude"),
                "punch_out_accuracy": r.get("punch_out_accuracy"),
                "punch_in_image": r.get("punch_in_image"),
                "punch_out_image": r.get("punch_out_image")
            })
    except Exception as e:
        print(f"Error in dashboard/summary recent query: {e}")
        db.rollback()

    # Compute attendance percentage across recent tracked days.
    att_pct = f"{round((month_present / month_tracked) * 100)}%" if month_tracked > 0 else "0%"

    # Fetch overall leave quota and category breakdowns for the employee.
    bal = db.query(LeaveBalance).filter(LeaveBalance.emp_code == effective_code).first()
    allowed = float(bal.allowed_leaves) if bal and bal.allowed_leaves is not None else 21.0
    used = float(bal.used_leaves) if bal and bal.used_leaves is not None else 0.0
    if allowed <= 0:
        allowed = 21.0
    avail = max(0.0, allowed - used)

    from app.services.leave_service import get_all_leaves_admin
    all_leaves = get_all_leaves_admin(db)
    user_leaves = [l for l in all_leaves if l.get("emp_code") == effective_code]

    cat_bals = _compute_category_leave_balances(db, effective_code, allowed, used)
    avail = cat_bals["totalAvailable"]
    name_str = f"{user.first_name or ''} {user.last_name or ''}".strip() if user else "Employee"

    try:
        employee_feeds = _build_employee_feeds(db, today)
    except Exception as e:
        print(f"Error building employee feeds: {e}")
        employee_feeds = []

    # Assemble consolidated dashboard payload expected by frontend/mobile clients.
    return {
        "employee": {
            "name": name_str or "Employee",
            "emp_code": user.emp_code if user else "EMP001",
            "email": user.email if user else "",
            "designation": user.designation if user else "Employee",
            "department": user.department if user else "General",
            "role": user.role if user else "employee",
            "profile_image": f"/{str(user.profile_image).replace('\\', '/').lstrip('/')}" if getattr(user, "profile_image", None) else None,
            "profileImage": f"/{str(user.profile_image).replace('\\', '/').lstrip('/')}" if getattr(user, "profile_image", None) else None,
            "avatar": f"/{str(user.profile_image).replace('\\', '/').lstrip('/')}" if getattr(user, "profile_image", None) else None,
            "photo": f"/{str(user.profile_image).replace('\\', '/').lstrip('/')}" if getattr(user, "profile_image", None) else None,
        },
        "stats": {
            "attendance": att_pct,
            "workingHours": today_hours,
            "leaveBalance": f"{int(avail)} days" if avail.is_integer() else f"{avail} days",
            "netSalary": "₹0"
        },
        "recentAttendance": recent,
        "leaveRequests": user_leaves[:5],
        "leaveBalances": {
            "casual": cat_bals["casual"],
            "sick": cat_bals["sick"],
            "optional": cat_bals["optional"]
        },
        "announcements": [],
        "employeeFeeds": employee_feeds
    }


# Function: get_announcements_root
# Purpose: Placeholder announcements endpoint returning an empty list for dashboard widgets.
# Inputs: None.
# Outputs: Empty list.
@app.get("/announcements")
@app.get("/api/announcements")
@app.get("/api/v1/announcements")
def get_announcements_root():
    return []


# Function: root
# Purpose: Basic service banner at `/` confirming the FastAPI backend is reachable.
# Inputs: None.
# Outputs: JSON dictionary with status OK.
@app.get("/")
def root():
    return {
        "message": "Attendance Backend Running",
        "status": "OK"
    }

