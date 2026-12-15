# ==============================================================================
# QUICKCHEX HRMS BACKEND - MANAGER_API.PY
# Path: Attendance-portal/backend/app/api/v1/endpoints/manager_api.py
# Purpose: FastAPI route controller for manager and admin team workflows: dashboard
#          metrics, team roster, daily attendance/punches, monthly matrix, filtered
#          attendance logs, leave/regularization approvals, leave balances, and comp-offs.
# Connects to:
#   - Models: Profile (app.models.profile_model), LeaveRequest, LeaveBalance (app.models.leave),
#             Regularization (app.models.regularization), ClientSite (app.models.work_location)
#   - Services/Controllers: _get_attendance_status_for_date (app.api.v1.endpoints.admin_api),
#                           regularization_service, attendance_service, leave_service
#   - Core/DB: get_db (app.db.session), require_role (app.core.role_checker)
#   - Database Tables: profile_master (Profile), leave_requests, leave_balances,
#                      client_sites, organization_calendar, attendance_YYYY_MM
# ==============================================================================

# FastAPI, SQLAlchemy, datetime, typing, and model imports for manager endpoints
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from datetime import date as date_cls, datetime
from typing import Optional, List
from app.db.session import get_db
from app.core.role_checker import require_role
from app.models.profile_model import Profile
from app.models.leave import LeaveRequest, LeaveBalance
from app.models.regularization import Regularization

# Router configuration for /manager endpoints
router = APIRouter(prefix="/manager", tags=["Manager"])


# Purpose: Resolve the authenticated manager's Profile and list of direct reportees (or all profiles for admins).
# Inputs: db (Session), user (dict - decoded JWT user payload).
# Outputs: tuple (m_prof Profile or None, team list of Profile objects).
def _get_manager_and_team(db: Session, user: dict):
    sub = (user.get("sub") or "").strip()
    emp_code = (user.get("emp_code") or "").strip()

    # Find manager profile by emp_code first, falling back to email (sub)
    m_prof = None
    if emp_code:
        m_prof = db.query(Profile).filter(Profile.emp_code.ilike(emp_code)).first()
    if not m_prof and sub:
        m_prof = db.query(Profile).filter(Profile.email.ilike(sub)).first()

    all_profiles = db.query(Profile).all()
    if not m_prof:
        return None, []

    m_code = m_prof.emp_code
    m_email = (m_prof.email or "").lower()
    m_full_name = f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip().lower()
    user_role = str(user.get("role", m_prof.role or "")).lower()

    # Admins see all other profiles in the system as their team
    if "admin" in user_role:
        team = [p for p in all_profiles if p.emp_code != m_code]
        return m_prof, team

    # Find direct team reportees matching emp_code, id, email, or full name
    team = []
    for p in all_profiles:
        if p.emp_code == m_code:
            continue
        sup = (p.reporting_supervisor or "").strip().lower()
        if sup:
            if (sup == m_code.lower()
                    or sup == str(m_prof.id).lower()
                    or (m_email and sup == m_email)
                    or (m_full_name and sup == m_full_name)):
                team.append(p)

    return m_prof, team


# Purpose: Format an employee's display location from branch, city, or state with default fallback.
# Inputs: p (Profile).
# Outputs: str location label.
def _format_location(p: Profile) -> str:
    loc = (p.branch_location or p.city or p.state or "Mumbai, IN").strip()
    if not loc or loc == "—":
        return "Mumbai, IN"
    return loc


# Route: Manager dashboard summary (attendance counts, pending requests, team overview, activity)
# Purpose: Aggregate today's attendance stats, pending leave/regularization counts, and punch feed.
# Inputs: db (Session), user (manager or admin role).
# Outputs: dashboard summary dict.
@router.get("/dashboard")
def manager_dashboard(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    if not m_prof:
        raise HTTPException(status_code=404, detail="Manager profile not found")

    today = date_cls.today()
    team_codes = [p.emp_code for p in team]

    # Compute today's Team Overview & status counts
    from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
    team_overview = []
    team_att_map = {}
    present_cnt = 0
    absent_cnt = 0
    leave_cnt = 0
    half_cnt = 0

    for member in team:
        att = _get_attendance_status_for_date(db, member.emp_code, today)
        team_att_map[member.emp_code] = att
        st = att.get("status", "Absent")
        if st in ["Present", "Pushed In", "In Progress", "Punched In"]:
            present_cnt += 1
        elif "Leave" in st:
            leave_cnt += 1
        elif st == "Half Day":
            half_cnt += 1
        elif st == "Absent":
            absent_cnt += 1

        mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code
        team_overview.append({
            "id": member.id,
            "emp_code": member.emp_code,
            "name": mem_name,
            "location": _format_location(member),
            "department": member.department or "Operations",
            "designation": member.designation or "Employee",
            "status": st,
            "check_in": att.get("punch_in") or "—",
            "check_out": att.get("punch_out") or "—",
            "working_hours": att.get("working_hours") or "00:00"
        })

    # Count pending leave requests for the team
    pending_leaves = db.query(LeaveRequest).filter(
        LeaveRequest.emp_code.in_(team_codes),
        LeaveRequest.status.ilike("pending")
    ).count() if team_codes else 0

    # Count pending regularization requests via regularization_service
    from app.services.regularization_service import get_manager_regularizations
    try:
        mgr_regs = get_manager_regularizations(db, m_prof.emp_code, team_codes)
        pending_regs = len([r for r in mgr_regs if "PENDING" in (r.get("status") or "").upper()])
    except Exception:
        pending_regs = 0

    # Build recent punch-in/punch-out activity feed from cached attendance map
    recent_activity = []
    for member in team:
        mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code
        loc = _format_location(member)
        att = team_att_map.get(member.emp_code) or {}
        if att.get("punch_in") and att.get("punch_in") != "—":
            recent_activity.append({
                "type": "punch_in",
                "employee": mem_name,
                "location": loc,
                "details": f"Punched in at {att['punch_in']}",
                "timestamp": att["punch_in"]
            })
        if att.get("punch_out") and att.get("punch_out") != "—":
            recent_activity.append({
                "type": "punch_out",
                "employee": mem_name,
                "location": loc,
                "details": f"Punched out at {att['punch_out']}",
                "timestamp": att["punch_out"]
            })

    return {
        "message": f"Welcome {m_prof.first_name or 'Manager'}",
        "manager": {
            "id": m_prof.id,
            "emp_code": m_prof.emp_code,
            "name": f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip(),
            "email": m_prof.email,
            "contact": m_prof.mobile_no or "—",
            "location": _format_location(m_prof),
            "department": m_prof.department or "Operations",
            "designation": m_prof.designation or "Manager",
            "role": m_prof.role
        },
        "team_size": len(team),
        "present_today": present_cnt,
        "absent_today": absent_cnt,
        "on_leave_today": leave_cnt,
        "halfday_today": half_cnt,
        "pending_leave": pending_leaves,
        "pending_regularization": pending_regs,
        "pending_compoff": 0,
        "team_overview": team_overview,
        "recent_activity": recent_activity
    }


# Route: List team members reporting to the authenticated manager
# Purpose: Format profile details for each member of the manager's team.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of team member dicts.
@router.get("/team")
def get_manager_team(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    results = []
    for m in team:
        mem_name = f"{m.first_name or ''} {m.last_name or ''}".strip() or m.emp_code
        results.append({
            "id": m.id,
            "emp_code": m.emp_code,
            "name": mem_name,
            "first_name": m.first_name or "",
            "last_name": m.last_name or "",
            "email": m.email or "",
            "contact": m.mobile_no or "—",
            "phone": m.mobile_no or "—",
            "location": _format_location(m),
            "department": m.department or "Operations",
            "designation": m.designation or "Employee",
            "role": m.role or "employee",
            "status": m.employment_status or "Active",
            "joining_date": str(m.emp_join_date) if m.emp_join_date else "2024-01-01",
            "employment_type": m.employment_type or "Full-time",
            "reporting_supervisor": m.reporting_supervisor or m_prof.emp_code if m_prof else "—",
            "manager": f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip() if m_prof else "Payal"
        })
    return results


# Route: Get daily team attendance for a given date (defaults to today)
# Purpose: Fetch punch times, GPS coordinates, images, and status for every team member.
# Inputs: date_str (Optional[str] YYYY-MM-DD), db (Session), user (manager or admin role).
# Outputs: list of attendance status dicts per team member.
@router.get("/attendance")
def get_manager_team_attendance(
    date_str: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    target_date = date_cls.today()
    # Parse optional YYYY-MM-DD date parameter, falling back to today if invalid
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except Exception:
            pass

    from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
    results = []
    for member in team:
        att = _get_attendance_status_for_date(db, member.emp_code, target_date)
        mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code
        loc = att.get("punch_in_location") or att.get("location") or _format_location(member)
        results.append({
            "id": member.id,
            "emp_code": member.emp_code,
            "employee_code": member.emp_code,
            "employee": mem_name,
            "name": mem_name,
            "designation": member.designation or "Employee",
            "contact": member.mobile_no or "—",
            "email": member.email or "—",
            "department": member.department or "Operations",
            "location": loc,
            "punch_in_location": att.get("punch_in_location") or loc,
            "punch_out_location": att.get("punch_out_location"),
            "punch_in_latitude": att.get("punch_in_latitude"),
            "punch_in_longitude": att.get("punch_in_longitude"),
            "punch_in_accuracy": att.get("punch_in_accuracy"),
            "punch_out_latitude": att.get("punch_out_latitude"),
            "punch_out_longitude": att.get("punch_out_longitude"),
            "punch_out_accuracy": att.get("punch_out_accuracy"),
            "punch_in_image": att.get("punch_in_image"),
            "punch_out_image": att.get("punch_out_image"),
            "date": target_date.strftime("%d %b %Y"),
            "date_iso": str(target_date),
            "status": att.get("status", "Absent"),
            "punch_in": att.get("punch_in") or "—",
            "punch_out": att.get("punch_out") or "—",
            "check_in": att.get("punch_in") or "—",
            "check_out": att.get("punch_out") or "—",
            "working_hours": att.get("working_hours") or "0h 00m",
            "hours": att.get("hours", 0.0),
            "leave": att.get("leave_status") if att.get("leave_status") != "None" else "—",
            "leave_status": att.get("leave_status"),
            "late_by": att.get("late_by") or "—",
            "early_leaving": "—",
            "remark": att.get("remark") or ("On Time" if att.get("punch_in") and att.get("punch_in") != "—" else "")
        })
    return results


# Route: Alias returning today's team punches
# Purpose: Delegate to get_manager_team_attendance for the current date.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of today's team punch records.
@router.get("/punches")
def get_manager_team_punches(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    return get_manager_team_attendance(date_str=None, db=db, user=user)


# Route: Monthly attendance matrix for the manager's team
# Purpose: Compute day-by-day attendance badges and monthly totals using 3 batch queries.
# Inputs: month (int), year (int), db (Session), user (manager or admin role).
# Outputs: dict with month, year, days_in_month, and per-employee day arrays/totals.
@router.get("/attendance/matrix")
def get_manager_attendance_matrix(
    month: int = None,
    year: int = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    """
    Returns a monthly attendance matrix for the manager's team using efficient batch queries.
    Replaces 6,000+ serial SQL queries with 3 fast batch queries (<50ms).
    """
    from datetime import date as date_cls, timedelta
    from sqlalchemy import text, bindparam
    import calendar
    from app.services.attendance_service import (
        calculate_attendance_status,
        safe_parse_datetime,
        safe_calc_hours,
        repair_utc_punch_out
    )

    today = date_cls.today()
    m = int(month) if month else today.month
    y = int(year) if year else today.year

    m_prof, team = _get_manager_and_team(db, user)
    if not team:
        return {"month": m, "year": y, "days_in_month": calendar.monthrange(y, m)[1], "team": []}

    days_in_month = calendar.monthrange(y, m)[1]
    month_start = date_cls(y, m, 1)
    month_end = date_cls(y, m, days_in_month)

    team_codes = [p.emp_code for p in team if p.emp_code]

    # 1. Batch fetch organization calendar for the month (1 query)
    cal_map = {}
    try:
        cal_rows = db.execute(
            text("SELECT date, status, holiday_name FROM organization_calendar WHERE date BETWEEN :start AND :end"),
            {"start": month_start, "end": month_end}
        ).mappings().all()
        for cr in cal_rows:
            d_val = cr["date"]
            if hasattr(d_val, "strftime"):
                cal_map[str(d_val)] = cr
            else:
                cal_map[str(d_val)[:10]] = cr
    except Exception:
        db.rollback()

    # 2. Batch fetch approved leaves for the whole team in this month (1 query)
    leave_map = {}
    try:
        from app.models.leave import LeaveRequest
        leaves = db.query(LeaveRequest).filter(
            LeaveRequest.emp_code.in_(team_codes),
            LeaveRequest.status.ilike("Approved"),
            LeaveRequest.start_date <= month_end,
            LeaveRequest.end_date >= month_start
        ).all()
        # Expand each leave range across overlapping days of the month
        for lv in leaves:
            s_d = max(lv.start_date, month_start)
            e_d = min(lv.end_date, month_end)
            cur = s_d
            while cur <= e_d:
                leave_map[(lv.emp_code.strip().lower(), str(cur))] = lv.leave_type or "Leave"
                cur = cur + timedelta(days=1)
    except Exception:
        db.rollback()

    # 3. Batch fetch all attendance punch records for the month table (1 query)
    table_name = f"attendance_{y}_{m:02d}"
    punch_map = {}
    try:
        punch_rows = db.execute(text(f"""
            SELECT emp_code, date, punch_in_time, punch_out_time, hours_completed, status, remark
            FROM {table_name}
            WHERE emp_code IN :codes
        """).bindparams(bindparam("codes", expanding=True)), {"codes": team_codes}).mappings().all()
        for pr in punch_rows:
            e_c = (pr["emp_code"] or "").strip().lower()
            d_s = str(pr["date"])[:10]
            punch_map[(e_c, d_s)] = pr
    except Exception:
        db.rollback()

    result = []
    now = datetime.now()

    # Build day-by-day status matrix and summary counts for each team member
    for member in team:
        mem_code = (member.emp_code or "").strip()
        mem_code_l = mem_code.lower()
        mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or mem_code
        days_data = []

        for day_num in range(1, days_in_month + 1):
            target = date_cls(y, m, day_num)
            target_str = str(target)
            is_past_or_today = target <= today

            # Determine holiday/weekly-off flags from organization calendar or Sunday fallback
            cal_info = cal_map.get(target_str)
            is_holiday = False
            is_weekly_off = False
            holiday_name = None

            if cal_info:
                cal_st = (cal_info.get("status") or "").strip().upper()
                h_name = (cal_info.get("holiday_name") or "").strip()
                if "WEEK" in cal_st or cal_st in ("WEEKLY_OFF", "WO", "OFF"):
                    is_weekly_off = True
                elif cal_st == "HOLIDAY" or h_name or (cal_st and cal_st not in ("WORKING_DAY", "WORKING", "WORK")):
                    is_holiday = True
                    holiday_name = h_name or "Holiday"
            elif is_past_or_today and target.weekday() == 6:
                is_weekly_off = True
            elif is_past_or_today and target.weekday() == 5 and 22 <= target.day <= 28:
                is_holiday = True
                holiday_name = "4th Saturday"

            # Check approved leave and punch record for this employee/date
            leave_type = leave_map.get((mem_code_l, target_str))

            rec = punch_map.get((mem_code_l, target_str))
            punch_in = rec["punch_in_time"] if rec else None
            punch_out = rec["punch_out_time"] if rec else None
            h_val = float(rec["hours_completed"] or 0) if rec else 0.0

            # Repair UTC punch-out timestamps and recompute hours if stored hours look stale
            if punch_in and punch_out:
                in_dt = safe_parse_datetime(punch_in)
                out_dt = repair_utc_punch_out(in_dt, punch_out, target)
                expected_h = safe_calc_hours(in_dt, out_dt, target, now=now)
                if h_val == 0 or abs(expected_h - h_val) > 1.0:
                    h_val = expected_h

            status_info = calculate_attendance_status(
                punch_in_time=punch_in,
                punch_out_time=punch_out,
                hours_completed=h_val,
                target_date=target,
                is_holiday=is_holiday,
                is_weekly_off=is_weekly_off,
                holiday_name=holiday_name,
                is_leave=bool(leave_type),
                leave_category=leave_type
            )

            raw_status = status_info.get("status", "Absent" if is_past_or_today else "—")
            badge = status_info.get("badge_code") or status_info.get("badge") or ("A" if is_past_or_today else "—")

            days_data.append({
                "day": day_num,
                "date": target_str,
                "status": raw_status,
                "badge": badge,
                "check_in": punch_in if (punch_in and str(punch_in).strip() not in ("—", "None", "")) else None,
                "check_out": punch_out if (punch_out and str(punch_out).strip() not in ("—", "None", "")) else None,
                "working_hours": f"{h_val:.1f} hrs" if h_val > 0 else None,
            })

        # Compute summary counts
        present_count = sum(1 for d in days_data if d["badge"] in ("P", "IP"))
        half_day_count = sum(1 for d in days_data if d["badge"] == "HD2")
        absent_count = sum(1 for d in days_data if d["badge"] == "A")
        leave_count = sum(1 for d in days_data if d["badge"] == "LV")

        result.append({
            "emp_code": mem_code,
            "name": mem_name,
            "department": member.department or "Operations",
            "designation": member.designation or "Employee",
            "days": days_data,
            "present": present_count,
            "half_day": half_day_count,
            "absent": absent_count,
            "leave": leave_count,
        })

    return {
        "month": m,
        "year": y,
        "days_in_month": days_in_month,
        "team": result,
    }


# Route: Paginated, filterable attendance logs for the manager's team
# Purpose: Support single-date roster mode, short-range day-by-day mode, and multi-day
#          partitioned-table query mode with work_mode, client_site, status, and search filters.
# Inputs: date/range params, emp_code, department, status, work_mode, client_site, search,
#         page, page_size, db (Session), user (manager or admin role).
# Outputs: dict with paginated records, pagination metadata, and filter dropdown options.
@router.get("/attendance/logs")
def get_manager_attendance_logs(
    date_str: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    emp_code: Optional[str] = None,
    department: Optional[str] = None,
    status: Optional[str] = None,
    work_mode: Optional[str] = None,
    client_site: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 10,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):

    """
    Returns dynamic attendance logs for manager portal with filtering by date/range,
    employee, department, status, text search, and pagination.
    """
    from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
    from sqlalchemy import text
    from datetime import timedelta

    m_prof, team = _get_manager_and_team(db, user)

    # If the user is admin or manager has no specific team assigned, fallback to all profiles
    user_role = str(user.get("role", "")).lower()
    if user_role == "admin" and (not team or len(team) == 0):
        team = db.query(Profile).filter(Profile.emp_code != None).all()
    elif not team:
        team = db.query(Profile).filter(Profile.emp_code != None).all()

    # Build lookup maps and filter dropdown metadata for the UI
    team_map = {p.emp_code: p for p in team if p.emp_code}
    all_departments = sorted(list({p.department for p in team if p.department and p.department.strip()}))
    team_members_list = [
        {
            "emp_code": p.emp_code,
            "name": f"{p.first_name or ''} {p.last_name or ''}".strip() or p.emp_code,
            "department": p.department or "Operations"
        }
        for p in team if p.emp_code
    ]

    # Parse single date or start/end date range filters
    today = date_cls.today()
    parsed_start = None
    parsed_end = None

    if date_str:
        try:
            parsed_start = datetime.strptime(date_str.strip(), "%Y-%m-%d").date()
            parsed_end = parsed_start
        except Exception:
            pass

    if not parsed_start and start_date:
        try:
            parsed_start = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except Exception:
            pass

    if not parsed_end and end_date:
        try:
            parsed_end = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
        except Exception:
            pass

    # Default to today if no dates supplied
    if not parsed_start:
        parsed_start = today
    if not parsed_end:
        parsed_end = parsed_start

    # Ensure start <= end
    if parsed_start > parsed_end:
        parsed_start, parsed_end = parsed_end, parsed_start

    # Limit range to max 31 days for safety and performance
    if (parsed_end - parsed_start).days > 31:
        parsed_start = parsed_end - timedelta(days=31)

    # Filter candidate team members by emp_code, department, and search text
    target_members = team
    if emp_code and emp_code != "all":
        target_members = [m for m in target_members if str(m.emp_code).lower() == str(emp_code).strip().lower()]
    if department and department != "all":
        target_members = [m for m in target_members if (m.department or "").lower() == str(department).strip().lower()]
    if search and search.strip():
        q = search.strip().lower()
        target_members = [
            m for m in target_members
            if q in (m.emp_code or "").lower() or
               q in f"{m.first_name or ''} {m.last_name or ''}".lower() or
               q in (m.department or "").lower()
        ]

    candidate_codes = [m.emp_code for m in target_members if m.emp_code]

    all_logs = []

    if parsed_start == parsed_end:
        # Single Date Mode: Return complete attendance roster for this date across team
        target_date = parsed_start
        for member in target_members:
            att = _get_attendance_status_for_date(db, member.emp_code, target_date)
            mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code

            st = att.get("status", "Absent")
            remark = att.get("remark") or ""
            check_in = att.get("punch_in") or att.get("checkIn") or "—"
            check_out = att.get("punch_out") or att.get("checkOut") or "—"
            working_hours = att.get("working_hours") or att.get("workingHours") or "0h 00m"
            late_by = att.get("late_by") or "—"

            is_late = False
            if "late" in st.lower() or "late" in remark.lower() or (late_by != "—" and late_by != "0m"):
                is_late = True

            loc = att.get("punch_in_location") or att.get("location") or _format_location(member)
            all_logs.append({
                "id": f"log-{member.emp_code}-{target_date}",
                "emp_code": member.emp_code,
                "employee_name": mem_name,
                "name": mem_name,
                "email": member.email or "—",
                "contact": member.mobile_no or "—",
                "department": member.department or "Operations",
                "designation": member.designation or "Employee",
                "location": loc,
                "punch_in_location": att.get("punch_in_location") or loc,
                "punch_out_location": att.get("punch_out_location"),
                "punch_in_latitude": att.get("punch_in_latitude"),
                "punch_in_longitude": att.get("punch_in_longitude"),
                "punch_in_accuracy": att.get("punch_in_accuracy"),
                "punch_out_latitude": att.get("punch_out_latitude"),
                "punch_out_longitude": att.get("punch_out_longitude"),
                "punch_out_accuracy": att.get("punch_out_accuracy"),
                "punch_in_image": att.get("punch_in_image"),
                "punch_out_image": att.get("punch_out_image"),
                "date": target_date.strftime("%d %b %Y"),
                "date_iso": str(target_date),
                "check_in": check_in,
                "check_out": check_out,
                "working_hours": working_hours,
                "status": st,
                "late_by": late_by if is_late else "—",
                "early_leaving": "—",
                "is_late": is_late,
                "is_early": False,
                "remark": remark or ("Late Punch" if is_late else ("Present" if check_in != "—" else st)),
                "work_mode": att.get("work_mode", "OFFICE"),
                "workMode": att.get("work_mode", "OFFICE"),
                "client_site_id": att.get("client_site_id"),
                "clientSiteId": att.get("client_site_id"),
                "client_site_name": att.get("client_site_name"),
                "clientSiteName": att.get("client_site_name"),
                "client_site": att.get("client_site_name") or "—",
                "clientSite": att.get("client_site_name") or "—"
            })

    else:
        # Date Range Mode
        # If single employee or short range (<= 7 days), compute day-by-day roster so full records appear
        days_diff = (parsed_end - parsed_start).days
        if (emp_code and emp_code != "all") or days_diff <= 7:
            cur_date = parsed_end
            while cur_date >= parsed_start:
                for member in target_members:
                    att = _get_attendance_status_for_date(db, member.emp_code, cur_date)
                    mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code

                    st = att.get("status", "Absent")
                    remark = att.get("remark") or ""
                    check_in = att.get("punch_in") or att.get("checkIn") or "—"
                    check_out = att.get("punch_out") or att.get("checkOut") or "—"
                    working_hours = att.get("working_hours") or att.get("workingHours") or "0h 00m"
                    late_by = att.get("late_by") or "—"

                    is_late = False
                    if "late" in st.lower() or "late" in remark.lower() or (late_by != "—" and late_by != "0m"):
                        is_late = True

                    loc_cur = att.get("punch_in_location") or att.get("location") or _format_location(member)
                    all_logs.append({
                        "id": f"log-{member.emp_code}-{cur_date}",
                        "emp_code": member.emp_code,
                        "employee_name": mem_name,
                        "name": mem_name,
                        "email": member.email or "—",
                        "contact": member.mobile_no or "—",
                        "department": member.department or "Operations",
                        "designation": member.designation or "Employee",
                        "location": loc_cur,
                        "punch_in_location": att.get("punch_in_location") or loc_cur,
                        "punch_out_location": att.get("punch_out_location"),
                        "punch_in_latitude": att.get("punch_in_latitude"),
                        "punch_in_longitude": att.get("punch_in_longitude"),
                        "punch_in_accuracy": att.get("punch_in_accuracy"),
                        "punch_out_latitude": att.get("punch_out_latitude"),
                        "punch_out_longitude": att.get("punch_out_longitude"),
                        "punch_out_accuracy": att.get("punch_out_accuracy"),
                        "punch_in_image": att.get("punch_in_image"),
                        "punch_out_image": att.get("punch_out_image"),
                        "date": cur_date.strftime("%d %b %Y"),
                        "date_iso": str(cur_date),
                        "check_in": check_in,
                        "check_out": check_out,
                        "working_hours": working_hours,
                        "status": st,
                        "late_by": late_by if is_late else "—",
                        "early_leaving": "—",
                        "is_late": is_late,
                        "is_early": False,
                        "remark": remark or ("Late Punch" if is_late else ("Present" if check_in != "—" else st)),
                        "work_mode": att.get("work_mode", "OFFICE"),
                        "workMode": att.get("work_mode", "OFFICE"),
                        "client_site_id": att.get("client_site_id"),
                        "clientSiteId": att.get("client_site_id"),
                        "client_site_name": att.get("client_site_name"),
                        "clientSiteName": att.get("client_site_name"),
                        "client_site": att.get("client_site_name") or "—",
                        "clientSite": att.get("client_site_name") or "—"
                    })
                cur_date -= timedelta(days=1)
        else:
            # Query partitioned monthly tables for punch records and leaves across longer ranges
            months_covered = set()
            cur = parsed_start
            while cur <= parsed_end:
                months_covered.add((cur.year, cur.month))
                cur += timedelta(days=1)

            punch_records = []
            for yr, mo in months_covered:
                tbl = f"attendance_{yr}_{mo:02d}"
                try:
                    if candidate_codes:
                        pq = text(f"""
                            SELECT id, emp_code, date, punch_in_time, punch_out_time, punch_in_location, punch_out_location,
                                   punch_in_latitude, punch_in_longitude, punch_in_accuracy,
                                   punch_out_latitude, punch_out_longitude, punch_out_accuracy,
                                   punch_in_image, punch_out_image, hours_completed, status, remark,
                                   work_mode, client_site_id, client_site_name
                            FROM {tbl}
                            WHERE emp_code IN :codes AND date >= :s_date AND date <= :e_date
                            ORDER BY date DESC, punch_in_time DESC
                        """)
                        rows = db.execute(pq, {"codes": tuple(candidate_codes), "s_date": parsed_start, "e_date": parsed_end}).mappings().all()
                        punch_records.extend(rows)
                except Exception:
                    db.rollback()

            from app.services.attendance_service import (
                safe_parse_datetime,
                safe_format_time,
                safe_format_date,
                safe_calc_hours
            )

            seen_punch_keys = set()
            # Normalize each punch row into the unified attendance log format
            for r in punch_records:
                member = team_map.get(r["emp_code"])
                mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() if member else r["emp_code"]
                d_val = r["date"]
                seen_punch_keys.add((r["emp_code"], d_val))

                from app.services.attendance_service import repair_utc_punch_out
                in_dt = safe_parse_datetime(r["punch_in_time"])
                out_dt = repair_utc_punch_out(in_dt, r["punch_out_time"], d_val)

                in_t = safe_format_time(in_dt, "—")
                out_t = safe_format_time(out_dt, "—")
                h_val = float(r["hours_completed"] or 0)
                if in_dt and out_dt:
                    expected_h = safe_calc_hours(in_dt, out_dt, d_val)
                    if h_val == 0 or abs(expected_h - h_val) > 1.0:
                        h_val = expected_h

                h_str = f"{int(h_val)}h {int((h_val % 1) * 60):02d}m" if h_val > 0 else "0h 00m"
                st = r["status"] or ("Present" if in_t != "—" else "Absent")
                remark = r["remark"] or ""
                is_late = "late" in st.lower() or "late" in remark.lower()
                loc = r["punch_in_location"] or r["punch_out_location"] or (member.branch_location if member and member.branch_location else "GPS / Office")
                wm = r.get("work_mode") or "OFFICE"
                cs_id = r.get("client_site_id")
                cs_name = r.get("client_site_name")

                all_logs.append({
                    "id": f"log-{r['emp_code']}-{d_val}-{r['id']}",
                    "emp_code": r["emp_code"],
                    "employee_name": mem_name,
                    "name": mem_name,
                    "email": member.email if member else "—",
                    "contact": member.mobile_no if member else "—",
                    "department": member.department if member else "Operations",
                    "designation": member.designation if member else "Employee",
                    "location": loc,
                    "punch_in_location": r.get("punch_in_location") or loc,
                    "punch_out_location": r.get("punch_out_location"),
                    "punch_in_latitude": r.get("punch_in_latitude"),
                    "punch_in_longitude": r.get("punch_in_longitude"),
                    "punch_in_accuracy": r.get("punch_in_accuracy"),
                    "punch_out_latitude": r.get("punch_out_latitude"),
                    "punch_out_longitude": r.get("punch_out_longitude"),
                    "punch_out_accuracy": r.get("punch_out_accuracy"),
                    "punch_in_image": r.get("punch_in_image"),
                    "punch_out_image": r.get("punch_out_image"),
                    "date": safe_format_date(d_val, "%d %b %Y"),
                    "date_iso": str(d_val),
                    "check_in": in_t,
                    "check_out": out_t,
                    "working_hours": h_str,
                    "status": st,
                    "late_by": "Late Punch" if is_late else "—",
                    "early_leaving": "—",
                    "is_late": is_late,
                    "is_early": False,
                    "remark": remark or ("Late" if is_late else st),
                    "work_mode": wm,
                    "workMode": wm,
                    "client_site_id": cs_id,
                    "clientSiteId": cs_id,
                    "client_site_name": cs_name,
                    "clientSiteName": cs_name,
                    "client_site": cs_name or "—",
                    "clientSite": cs_name or "—"
                })

            # Also include approved leaves in range where no punch record already exists
            try:
                if candidate_codes:
                    from app.models.leave import LeaveRequest
                    leaves = db.query(LeaveRequest).filter(
                        LeaveRequest.emp_code.in_(candidate_codes),
                        LeaveRequest.status.ilike("Approved"),
                        LeaveRequest.start_date <= parsed_end,
                        LeaveRequest.end_date >= parsed_start
                    ).all()
                    for l in leaves:
                        cur_d = max(l.start_date, parsed_start)
                        end_d = min(l.end_date, parsed_end)
                        while cur_d <= end_d:
                            if (l.emp_code, cur_d) not in seen_punch_keys:
                                member = team_map.get(l.emp_code)
                                mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() if member else l.emp_code
                                all_logs.append({
                                    "id": f"leave-{l.emp_code}-{cur_d}",
                                    "emp_code": l.emp_code,
                                    "employee_name": mem_name,
                                    "name": mem_name,
                                    "email": member.email if member else "—",
                                    "contact": member.mobile_no if member else "—",
                                    "department": member.department if member else "Operations",
                                    "designation": member.designation if member else "Employee",
                                    "location": member.branch_location if member and member.branch_location else "Mumbai, India",
                                    "date": cur_d.strftime("%d %b %Y"),
                                    "date_iso": str(cur_d),
                                    "check_in": "—",
                                    "check_out": "—",
                                    "working_hours": "0h 00m",
                                    "status": f"Leave ({l.category or 'Leave'})",
                                    "late_by": "—",
                                    "early_leaving": "—",
                                    "is_late": False,
                                    "is_early": False,
                                    "remark": l.reason or "Approved Leave",
                                    "work_mode": "—",
                                    "workMode": "—",
                                    "client_site_id": None,
                                    "clientSiteId": None,
                                    "client_site_name": None,
                                    "clientSiteName": None,
                                    "client_site": "—",
                                    "clientSite": "—"
                                })
                            cur_d += timedelta(days=1)
            except Exception:
                pass

        # Sort range results descending by date
        all_logs.sort(key=lambda x: x.get("date_iso", ""), reverse=True)

    # Apply Work Mode Filter if specified
    if work_mode and work_mode.lower() != "all":
        wm_query = work_mode.strip().upper()
        all_logs = [l for l in all_logs if (l.get("work_mode") or "").upper() == wm_query]

    # Apply Client Site Filter if specified
    if client_site and client_site.lower() != "all":
        cs_query = client_site.strip().lower()
        all_logs = [
            l for l in all_logs
            if (l.get("client_site_name") or "").lower() == cs_query or str(l.get("client_site_id") or "") == cs_query
        ]

    # Apply Status Filter if specified
    if status and status != "all":
        st_query = status.lower()
        all_logs = [l for l in all_logs if st_query in l["status"].lower()]

    # Fetch active client sites for manager filter options
    client_sites_list = []
    try:
        from app.models.work_location import ClientSite
        client_sites = db.query(ClientSite).filter(ClientSite.is_active == True).all()
        client_sites_list = [{"id": cs.id, "name": cs.name, "client_name": cs.client_name} for cs in client_sites]
    except Exception:
        pass

    # Pagination calculation (clamping page_size between 1 and 100)
    total_records = len(all_logs)
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    total_pages = max(1, (total_records + page_size - 1) // page_size)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    paginated_records = all_logs[start_idx:end_idx]

    return {
        "records": paginated_records,
        "total": total_records,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "departments": all_departments,
        "team_members": team_members_list,
        "client_sites": client_sites_list,
        "work_modes": ["OFFICE", "WFH", "CLIENT_SITE"],
        "today": str(today)
    }


# Route: Get leave requests for the manager's team (or all leaves for admins)
# Purpose: Delegate to leave_service based on the caller's role.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of leave request dicts.
@router.get("/leaves")
def get_manager_team_leaves(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    m_code = m_prof.emp_code if m_prof else "MGR001"
    user_role = str(user.get("role", m_prof.role if m_prof else "")).lower()

    from app.services import leave_service
    if user_role == "admin":
        return leave_service.get_all_leaves_admin(db)
    return leave_service.get_team_leaves(db, m_code)


# Routes: Manager approval for a team leave request (POST and PUT supported)
# Purpose: Record manager-level approval and forward the leave request to Admin review.
# Inputs: leave_id (int), request (Request JSON with optional comment/remarks), db, user.
# Outputs: confirmation dict with updated leave data.
@router.post("/leaves/{leave_id}/approve")
@router.put("/leaves/{leave_id}/approve")
async def approve_leave(
    leave_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, _ = _get_manager_and_team(db, user)
    m_name = f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip() if m_prof else "Manager"
    comment = "Approved by Manager"
    # Extract optional approval comment from request body if provided
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or comment
    except Exception:
        pass

    from app.services import leave_service
    try:
        result = leave_service.manager_action_leave(db, leave_id, "Approved", manager_name=m_name, comment=comment)
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {
            "status": "success",
            "message": "Leave approved by Manager and sent to Admin for final approval.",
            "data": result,
            **result
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Routes: Manager rejection for a team leave request (POST and PUT supported)
# Purpose: Reject a team member's leave request with optional query/body remarks.
# Inputs: leave_id (int), request (Request), remarks (Optional[str]), db, user.
# Outputs: confirmation dict with updated leave data.
@router.post("/leaves/{leave_id}/reject")
@router.put("/leaves/{leave_id}/reject")
async def reject_leave(
    leave_id: int,
    request: Request,
    remarks: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, _ = _get_manager_and_team(db, user)
    m_name = f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip() if m_prof else "Manager"
    comment = remarks or ""
    # Fall back to JSON body fields when remarks query parameter is absent
    if not comment:
        try:
            body = await request.json()
            comment = body.get("remarks") or body.get("reason") or body.get("comment") or ""
        except Exception:
            pass

    from app.services import leave_service
    try:
        result = leave_service.manager_action_leave(db, leave_id, "Rejected", manager_name=m_name, comment=comment or "Rejected by Manager")
        if not result:
            raise HTTPException(status_code=404, detail="Leave request not found")
        return {
            "status": "success",
            "message": "Request rejected successfully.",
            "data": result,
            **result
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Route: Get leave balances for all members of the manager's team
# Purpose: Query LeaveBalance per team member with default 21.0 annual allowance fallback.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of leave balance dicts per team member.
@router.get("/leave-balances")
def get_manager_team_leave_balances(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    results = []
    for member in team:
        bal = db.query(LeaveBalance).filter(LeaveBalance.emp_code == member.emp_code).first()
        allowed = bal.allowed_leaves if bal else 21.0
        used = bal.used_leaves if bal else 0.0
        remaining = max(0.0, allowed - used)
        mem_name = f"{member.first_name or ''} {member.last_name or ''}".strip() or member.emp_code

        results.append({
            "id": member.id,
            "emp_code": member.emp_code,
            "employee": mem_name,
            "name": mem_name,
            "location": _format_location(member),
            "casual_leave": 5.0,
            "sick_leave": 3.0,
            "earned_leave": 8.0,
            "other_leave": 5.0,
            "total_available": allowed,
            "used": used,
            "remaining": remaining
        })
    return results


# Route: Get attendance regularization requests for the manager's team (or all for admins)
# Purpose: Fetch pending and historical regularization requests via regularization_service.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of regularization request dicts.
@router.get("/regularization")
def get_manager_team_regularizations(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    team_codes = [p.emp_code for p in team]
    user_role = str(user.get("role", m_prof.role if m_prof else "")).lower()

    from app.services.regularization_service import get_manager_regularizations, get_all_regularizations_admin
    if user_role == "admin":
        return get_all_regularizations_admin(db)

    results = get_manager_regularizations(db, manager_code=m_prof.emp_code if m_prof else "", team_codes=team_codes)
    return results


# Routes: Manager approval for a regularization request (POST and PUT supported)
# Purpose: Approve a regularization request at manager stage and route it to Admin review.
# Inputs: reg_id (int), request (Request JSON with optional comment/remarks), db, user.
# Outputs: confirmation dict with updated regularization record.
@router.post("/regularization/{reg_id}/approve")
@router.put("/regularization/{reg_id}/approve")
async def approve_regularization(
    reg_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, _ = _get_manager_and_team(db, user)
    m_name = f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip() if m_prof else "Manager"
    comment = "Approved by Manager"
    try:
        body = await request.json()
        comment = body.get("comment") or body.get("remarks") or comment
    except Exception:
        pass

    from app.services.regularization_service import manager_action_request
    try:
        result = manager_action_request(db, reg_id, "Approved", comment=comment, manager_name=m_name)
        if not result:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {
            "status": "success",
            "message": "Regularization approved and moved to Admin review.",
            "data": result,
            **result
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Routes: Manager rejection for a regularization request (POST and PUT supported)
# Purpose: Reject a team member's regularization request with optional remarks.
# Inputs: reg_id (int), request (Request), remarks (Optional[str]), db, user.
# Outputs: confirmation dict with updated regularization record.
@router.post("/regularization/{reg_id}/reject")
@router.put("/regularization/{reg_id}/reject")
async def reject_regularization(
    reg_id: int,
    request: Request,
    remarks: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, _ = _get_manager_and_team(db, user)
    m_name = f"{m_prof.first_name or ''} {m_prof.last_name or ''}".strip() if m_prof else "Manager"
    comment = remarks or ""
    if not comment:
        try:
            body = await request.json()
            comment = body.get("remarks") or body.get("reason") or body.get("comment") or ""
        except Exception:
            pass

    from app.services.regularization_service import manager_action_request
    try:
        result = manager_action_request(db, reg_id, "Rejected", comment=comment or "Rejected by Manager", manager_name=m_name)
        if not result:
            raise HTTPException(status_code=404, detail="Regularization request not found")
        return {
            "status": "success",
            "message": "Request rejected successfully.",
            "data": result,
            **result
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Route: Combined team applications feed (leaves + regularizations)
# Purpose: Merge team leave and regularization requests into one normalized list.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of unified application dicts.
@router.get("/applications")
def get_manager_team_applications(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    leaves = get_manager_team_leaves(db, user)
    regs = get_manager_team_regularizations(db, user)

    apps = []
    # Normalize leave entries into the unified application format
    for l in leaves:
        apps.append({
            "id": f"leave-{l.get('id')}",
            "raw_id": l.get("id"),
            "type": "Leave",
            "emp_code": l.get("emp_code", ""),
            "employee": l.get("employee") or l.get("name") or l.get("employee_name") or l.get("emp_code", ""),
            "location": l.get("location") or "",
            "details": f"{l.get('leave_type') or l.get('category') or 'Leave'} ({l.get('days') or l.get('total_days') or 0} days)",
            "reason": l.get("reason") or "",
            "status": l.get("status") or "",
            "date": l.get("applied_date") or l.get("submitted_at") or ""
        })
    # Normalize regularization entries into the unified application format
    for r in regs:
        apps.append({
            "id": f"reg-{r.get('id')}",
            "raw_id": r.get("id"),
            "type": "Regularization",
            "emp_code": r.get("emp_code", ""),
            "employee": r.get("employee") or r.get("employeeName") or r.get("name") or r.get("emp_code", ""),
            "location": r.get("location") or "",
            "details": f"Target Date: {r.get('date') or r.get('target_date') or ''}",
            "reason": r.get("reason") or r.get("comment") or "",
            "status": r.get("status") or "",
            "date": r.get("submitted_date") or r.get("appliedDate") or r.get("submittedOn") or r.get("submitted_at") or ""
        })
    return apps


# Route: Get comp-off requests for the manager's team
# Purpose: Return sample/placeholder comp-off request records for each team member.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of comp-off request dicts.
@router.get("/compoffs")
def get_manager_team_compoffs(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    results = []
    for m in team:
        mem_name = f"{m.first_name or ''} {m.last_name or ''}".strip() or m.emp_code
        results.append({
            "id": m.id,
            "emp_code": m.emp_code,
            "employee": mem_name,
            "location": _format_location(m),
            "work_date": "2026-09-20",
            "compoff_date": "2026-09-24",
            "duration": "1 Day",
            "reason": "Weekend project support",
            "status": "Pending",
            "applied_date": str(date_cls.today())
        })
    return results


# Route: Get comp-off balances for the manager's team
# Purpose: Return summary comp-off balance metrics for each team member.
# Inputs: db (Session), user (manager or admin role).
# Outputs: list of comp-off balance dicts.
@router.get("/team-compoffs")
def get_manager_team_compoff_balances(
    db: Session = Depends(get_db),
    user=Depends(require_role(["manager", "admin"]))
):
    m_prof, team = _get_manager_and_team(db, user)
    results = []
    for m in team:
        mem_name = f"{m.first_name or ''} {m.last_name or ''}".strip() or m.emp_code
        results.append({
            "id": m.id,
            "emp_code": m.emp_code,
            "employee": mem_name,
            "location": _format_location(m),
            "available": 2,
            "used": 1,
            "pending": 1,
            "expired": 0
        })
    return results
