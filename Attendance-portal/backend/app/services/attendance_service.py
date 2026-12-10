# ==============================================================================
# Attendance Status & Hours Calculation Service (attendance_service.py)
# ==============================================================================
# Purpose: Centralizes Asia/Kolkata (IST) date/time parsing, legacy UTC punch-out
# timestamp repair, working-hours computation, and 9h/5h attendance status rules.
# Connected modules/tables: Uses app.db.session (engine, SessionLocal) and SQLAlchemy
# text() to scan and recalculate monthly attendance_YYYY_MM tables.
# ==============================================================================

# Standard library imports for dates, timezones, typing, and regex parsing
from datetime import datetime, date, time, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Optional, Any
import re

# All business calculations run in Asia/Kolkata (IST)
IST = ZoneInfo("Asia/Kolkata")


# Returns the current timezone-aware datetime in IST.
# Inputs: none. Output: current IST datetime.
def get_ist_now() -> datetime:
    """Returns the current timezone-aware datetime in Asia/Kolkata (IST)."""
    return datetime.now(IST)


# Returns today's calendar date in IST.
# Inputs: none. Output: current IST date.
def get_ist_today() -> date:
    """Returns today's date in Asia/Kolkata (IST)."""
    return datetime.now(IST).date()


# Converts a datetime to IST, attaching IST if the input is timezone-naive.
# Inputs: dt (Optional[datetime]). Output: IST-aware datetime or None.
def to_ist(dt: Optional[datetime]) -> Optional[datetime]:
    """
    Ensures a datetime is in Asia/Kolkata timezone.
    - If dt is timezone-aware (e.g. UTC), converts it to Asia/Kolkata.
    - If dt is timezone-naive, treats it as Asia/Kolkata local time and attaches IST.
    """
    if dt is None:
        return None
    # Treat naive datetimes as IST local time; convert aware datetimes to IST
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


# Parses any datetime, date, or string value into an IST-aware datetime.
# Inputs: v (Any). Output: IST-aware datetime or None if empty/unparseable.
def safe_parse_datetime(v: Any) -> Optional[datetime]:
    """Safely converts any datetime, date, or string representation to an Asia/Kolkata timezone-aware datetime object."""
    if not v:
        return None
    if isinstance(v, datetime):
        return to_ist(v)
    if isinstance(v, date):
        return datetime.combine(v, time.min, tzinfo=IST)
    if isinstance(v, str):
        v_str = v.strip()
        # Ignore empty strings and dash placeholders
        if not v_str or v_str in ("—", "-", "--"):
            return None
        # First try ISO format (handles offsets and trailing 'Z')
        try:
            iso_str = v_str.replace("Z", "+00:00") if v_str.endswith("Z") else v_str
            dt = datetime.fromisoformat(iso_str)
            return to_ist(dt)
        except Exception:
            pass

        # Fall back through supported date/time string formats
        for fmt in (
            "%Y-%m-%d %H:%M:%S.%f",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
            "%d-%m-%Y %H:%M:%S",
            "%d-%m-%Y %H:%M",
            "%d-%m-%Y",
            "%d %b %Y %I:%M %p",
            "%d %b %Y",
            "%I:%M %p",
            "%H:%M:%S",
            "%H:%M"
        ):
            try:
                parsed = datetime.strptime(v_str, fmt)
                return parsed.replace(tzinfo=IST)
            except ValueError:
                continue

    return None


# Parses a date, datetime, or string into a calendar date object.
# Inputs: v (Any). Output: date object or None.
def safe_parse_date(v: Any) -> Optional[date]:
    """Safely converts any date, datetime, or string to a date object."""
    if not v:
        return None
    if isinstance(v, datetime):
        return to_ist(v).date()
    if isinstance(v, date):
        return v
    dt = safe_parse_datetime(v)
    if dt:
        return dt.date()
    return None


# Formats a time input as a 12-hour "HH:MM AM/PM" string in IST.
# Inputs: v (Any), fallback (str). Output: formatted time string or fallback.
def safe_format_time(v: Any, fallback: str = "—") -> str:
    """Formats any time input to '07:10 AM' 12-hour format in Asia/Kolkata."""
    if not v or v in ("—", "-", "--"):
        return fallback
    dt = safe_parse_datetime(v)
    if dt:
        return dt.strftime("%I:%M %p")
    # Handle pre-formatted 12-hour strings like "7:10 am"
    if isinstance(v, str):
        s = v.strip()
        m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)$", s, re.I)
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)} {m.group(3).upper()}"
    return str(v) if v else fallback


# Formats a date input using the given strftime format (default "25 Sep 2026").
# Inputs: v (Any), fmt (str), fallback (str). Output: formatted date string or fallback.
def safe_format_date(v: Any, fmt: str = "%d %b %Y", fallback: str = "") -> str:
    """Formats any date input to '25 Sep 2026' format."""
    dt = safe_parse_datetime(v)
    if dt:
        return dt.strftime(fmt)
    d = safe_parse_date(v)
    if d:
        return d.strftime(fmt)
    return str(v) if v else fallback


# Repairs legacy punch-out timestamps that were stored in UTC instead of IST (+5h30m).
# Inputs: in_time, out_time, optional target_date. Output: corrected IST datetime or None.
def repair_utc_punch_out(in_time: Any, out_time: Any, target_date: Any = None) -> Optional[datetime]:
    """
    Auto-corrects any punch_out_time that was stored in UTC (5 hours 30 minutes behind IST).
    Handles:
    1. Direct inverted timestamps where out_dt < in_dt (e.g., in=10:00 AM, out=07:30 UTC -> 1:00 PM IST).
    2. Any logout that occurred at 6:00 PM IST or later (stored in UTC as 12:30 PM to 6:30 PM):
       Adding 5.5 hours restores the true logout time (6:00 PM to 11:59 PM IST) and full working hours.
    """
    in_dt = safe_parse_datetime(in_time)
    out_dt = safe_parse_datetime(out_time)
    if not out_dt:
        return None
    if not in_dt:
        return out_dt

    # 1. Direct inversion: punch-out appears earlier than punch-in
    if out_dt < in_dt:
        out_dt_shifted = out_dt + timedelta(hours=5, minutes=30)
        if out_dt_shifted >= in_dt:
            return out_dt_shifted

    # 2. Legacy records on or before 2026-10-19 affected by UTC storage
    t_date = safe_parse_date(target_date) or in_dt.date()
    if t_date and str(t_date) <= "2026-10-19":
        out_dt_shifted = out_dt + timedelta(hours=5, minutes=30)

        # Case A: Shifting +5h30m restores an evening logout (>= 18:00 IST) on the same day
        if out_dt_shifted.date() == in_dt.date() and out_dt_shifted.hour >= 18:
            shifted_duration = (out_dt_shifted - in_dt).total_seconds() / 3600.0
            orig_duration = (out_dt - in_dt).total_seconds() / 3600.0
            # Apply shift when it turns a truncated shift into a realistic 5-16h workday
            if 5.0 <= shifted_duration <= 16.0 and orig_duration < 9.0:
                return out_dt_shifted

        # Case B: Midday UTC logout (11:00-18:59) with short unshifted duration (< 5.5h)
        duration_hrs = (out_dt - in_dt).total_seconds() / 3600.0
        if duration_hrs < 5.5 and 11 <= out_dt.hour <= 18:
            shifted_duration = (out_dt_shifted - in_dt).total_seconds() / 3600.0
            if 5.5 <= shifted_duration <= 16.0 and 16 <= out_dt_shifted.hour <= 23:
                return out_dt_shifted

    return out_dt


# Calculates worked hours as a rounded float, including live elapsed hours for today's active punch.
# Inputs: punch_in, punch_out, target_date, now. Output: hours float (2 decimal places).
def safe_calc_hours(punch_in: Any, punch_out: Any, target_date: Any = None, now: Any = None) -> float:
    """Calculates worked hours float safely from any input types."""
    in_dt = safe_parse_datetime(punch_in)
    out_dt = repair_utc_punch_out(in_dt, punch_out, target_date)
    if not in_dt:
        return 0.0
    if out_dt and out_dt > in_dt:
        return round((out_dt - in_dt).total_seconds() / 3600.0, 2)
    # For an open punch-in on today's date, compute live elapsed hours up to now
    t_date = safe_parse_date(target_date)
    curr_now = safe_parse_datetime(now) or get_ist_now()
    if not out_dt and t_date and t_date == curr_now.date():
        return round(max(0.0, (curr_now - in_dt).total_seconds() / 3600.0), 2)
    return 0.0


# Computes standardized attendance status, badge code, and worked-hour metrics.
# Inputs: punch timestamps, hours_completed, target_date, leave/holiday/off flags, status_override, now.
# Output: dict with status, badge_code, is_active, hours, hours_completed, total_minutes, total_hours, working_hours.
def calculate_attendance_status(
    punch_in_time=None,
    punch_out_time=None,
    hours_completed=None,
    target_date=None,
    is_leave=False,
    leave_category=None,
    is_holiday=False,
    is_sunday=False,
    is_weekly_off=False,
    status_override=None,
    holiday_name=None,
    leave_type=None,
    now=None,
    **kwargs
) -> dict:
    """
    Centralized HRMS Attendance Status Calculator.
    AUTHORITATIVE BUSINESS RULES:
      - >= 540 minutes (9h 00m or more)  -> Present
      - >= 300 minutes (5h 00m) and < 540 minutes (< 9h 00m) -> Half Day
      - < 300 minutes (< 5h 00m)         -> Absent
      - Active Punch In (no Punch Out)   -> Punched In / In Progress (never final Present/Half Day/Absent)
      - Missing Punch (past day)         -> Missing Punch
      - Approved Leave                   -> Leave
      - Holiday                          -> Holiday
      - Weekly Off                       -> Weekly Off
    """
    # Resolve current IST reference date and parse punch timestamps
    curr_now = safe_parse_datetime(now) or get_ist_now()
    today = curr_now.date()

    in_dt = safe_parse_datetime(punch_in_time)
    out_dt = repair_utc_punch_out(in_dt, punch_out_time, target_date)
    t_date = safe_parse_date(target_date) or (in_dt.date() if in_dt else today)
    is_future = bool(t_date and t_date > today)

    # 1. Preserved status overrides (e.g., rejected by admin or manager)
    if status_override:
        norm_override = str(status_override).strip().title()
        if norm_override in ("Rejected", "Reject"):
            return {
                "status": "Rejected",
                "badge_code": "REJ",
                "is_active": False,
                "hours": float(hours_completed or 0),
                "hours_completed": float(hours_completed or 0),
                "total_minutes": int(float(hours_completed or 0) * 60),
                "total_hours": f"{int(float(hours_completed or 0))}h {int((float(hours_completed or 0) % 1) * 60):02d}m",
                "working_hours": f"{int(float(hours_completed or 0))}h {int((float(hours_completed or 0) % 1) * 60):02d}m"
            }

    # 2. Approved leave check
    if is_leave:
        eff_category = leave_category or leave_type
        cat_str = f" ({eff_category})" if eff_category else ""
        return {
            "status": f"Leave{cat_str}",
            "badge_code": "LV",
            "is_active": False,
            "hours": 0.0,
            "hours_completed": 0.0,
            "total_minutes": 0,
            "total_hours": "0h 00m",
            "working_hours": "0h 00m"
        }

    # 3. Holiday check
    if is_holiday:
        h_name = str(holiday_name).strip() if (holiday_name and str(holiday_name).strip()) else "Holiday"
        return {
            "status": h_name,
            "badge_code": "H",
            "is_active": False,
            "hours": 0.0,
            "hours_completed": 0.0,
            "total_minutes": 0,
            "total_hours": "0h 00m",
            "working_hours": "0h 00m"
        }

    # 4. Weekly off / past Sunday check
    if is_weekly_off or (is_sunday and not is_future):
        return {
            "status": "Weekly Off",
            "badge_code": "WO",
            "is_active": False,
            "hours": 0.0,
            "hours_completed": 0.0,
            "total_minutes": 0,
            "total_hours": "0h 00m",
            "working_hours": "0h 00m"
        }

    # 5. Invalid timestamp check (punch-out precedes punch-in)
    if in_dt and out_dt and out_dt < in_dt:
        return {
            "status": "Invalid",
            "badge_code": "INVALID",
            "is_active": False,
            "hours": 0.0,
            "hours_completed": 0.0,
            "total_minutes": 0,
            "total_hours": "0h 00m",
            "working_hours": "0h 00m"
        }

    # 6. Both punch-in and punch-out exist (completed shift)
    if in_dt is not None and out_dt is not None:
        diff_sec = max(0.0, (out_dt - in_dt).total_seconds())
        total_minutes = int(diff_sec // 60)
        hours_part = total_minutes // 60
        minutes_part = total_minutes % 60
        total_hours_formatted = f"{hours_part}h {minutes_part:02d}m"
        hours_float = round(diff_sec / 3600.0, 2)

        # Apply 9h (>= 540m) / 5h (>= 300m) business rule
        if total_minutes >= 540:
            status = "Present"
            badge_code = "P"
        elif total_minutes >= 300:
            status = "Half Day"
            badge_code = "HD"
        else:
            status = "Absent"
            badge_code = "A"

        return {
            "status": status,
            "badge_code": badge_code,
            "is_active": False,
            "hours": hours_float,
            "hours_completed": hours_float,
            "total_minutes": total_minutes,
            "total_hours": total_hours_formatted,
            "working_hours": total_hours_formatted
        }

    # 7. Punch-in exists with no punch-out (live shift today vs. missing punch on past day)
    if in_dt is not None and out_dt is None:
        if t_date == today:
            diff_m = max(0, int((curr_now - in_dt).total_seconds() // 60))
            live_h_str = f"{diff_m // 60}h {diff_m % 60:02d}m"
            live_h_val = round(diff_m / 60.0, 2)
            # Active punch: do not prematurely mark as Present / Half Day / Absent
            return {
                "status": "Punched In",
                "badge_code": "P",
                "is_active": True,
                "hours": live_h_val,
                "hours_completed": live_h_val,
                "total_minutes": diff_m,
                "total_hours": live_h_str,
                "working_hours": live_h_str
            }
        else:
            return {
                "status": "Missing Punch",
                "badge_code": "MP",
                "is_active": False,
                "hours": 0.0,
                "hours_completed": 0.0,
                "total_minutes": 0,
                "total_hours": "—",
                "working_hours": "—"
            }

    # 8. Hours completed provided without timestamps (legacy or manual override)
    if hours_completed is not None and float(hours_completed or 0) > 0:
        h_val = float(hours_completed)
        total_minutes = int(h_val * 60)
        h_part = total_minutes // 60
        m_part = total_minutes % 60
        total_hours_formatted = f"{h_part}h {m_part:02d}m"
        if total_minutes >= 540:
            status = "Present"
            badge_code = "P"
        elif total_minutes >= 300:
            status = "Half Day"
            badge_code = "HD"
        else:
            status = "Absent"
            badge_code = "A"

        return {
            "status": status,
            "badge_code": badge_code,
            "is_active": False,
            "hours": round(h_val, 2),
            "hours_completed": round(h_val, 2),
            "total_minutes": total_minutes,
            "total_hours": total_hours_formatted,
            "working_hours": total_hours_formatted
        }

    # 9. Future date with no attendance entry
    if t_date and t_date > today:
        return {
            "status": "Not Marked",
            "badge_code": "—",
            "is_active": False,
            "hours": 0.0,
            "hours_completed": 0.0,
            "total_minutes": 0,
            "total_hours": "—",
            "working_hours": "—"
        }

    # 10. Default absent when no punch or override exists
    return {
        "status": "Absent",
        "badge_code": "A",
        "is_active": False,
        "hours": 0.0,
        "hours_completed": 0.0,
        "total_minutes": 0,
        "total_hours": "0h 00m",
        "working_hours": "0h 00m"
    }


# Scans all monthly attendance_YYYY_MM tables and updates status/hours to match the 9h/5h rules.
# Inputs: optional db_session (SQLAlchemy Session). Output: integer count of updated rows.
def recalculate_database_attendance_records(db_session=None):
    """
    Scans existing attendance tables (e.g. attendance_YYYY_MM)
    and updates existing records based on the 9h / 5h business rules.
    Converts obsolete 'Completed' or improperly classified records into Present / Half Day / Absent.
    Preserves overrides like 'Rejected' or approved Leave.
    """
    from app.db.session import engine, SessionLocal
    from sqlalchemy import text
    import logging

    log = logging.getLogger("attendance_sync")
    session = db_session or SessionLocal()
    try:
        # Discover monthly attendance tables using the active SQL dialect's metadata catalog
        dialect = session.bind.dialect.name if session.bind else "sqlite"
        if dialect == "postgresql":
            res = session.execute(text("SELECT table_name FROM information_schema.tables WHERE table_name LIKE 'attendance_%'")).fetchall()
            table_names = [r[0] for r in res]
        else:
            res = session.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'attendance_%'")).fetchall()
            table_names = [r[0] for r in res]

        updated_count = 0
        for tbl in table_names:
            # Target only monthly attendance tables formatted as attendance_YYYY_MM
            parts = tbl.split("_")
            if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
                continue

            # Fetch rows that have both punch-in and punch-out timestamps
            rows = session.execute(text(f"""
                SELECT id, emp_code, date, punch_in_time, punch_out_time, hours_completed, status, remark
                FROM {tbl}
                WHERE punch_in_time IS NOT NULL AND punch_out_time IS NOT NULL
            """)).mappings().all()

            for r in rows:
                current_status = r["status"] or ""
                remark = r["remark"] or ""

                # Skip records that were rejected by an admin/manager
                if "reject" in current_status.lower() or "reject" in remark.lower():
                    continue

                # Recompute status and worked hours under the 9h/5h rule
                calc = calculate_attendance_status(
                    punch_in_time=r["punch_in_time"],
                    punch_out_time=r["punch_out_time"],
                    hours_completed=r["hours_completed"],
                    target_date=r["date"]
                )
                new_status = calc["status"]
                new_hours = calc["hours"]

                # Persist update only if status or hours changed beyond rounding tolerance
                if current_status != new_status or abs(float(r["hours_completed"] or 0) - new_hours) > 0.05:
                    session.execute(text(f"""
                        UPDATE {tbl}
                        SET status = :st,
                            hours_completed = :h
                        WHERE id = :id
                    """), {"st": new_status, "h": new_hours, "id": r["id"]})
                    updated_count += 1

        # Commit recalculated changes and log summary
        session.commit()
        if updated_count > 0:
            log.info(f"Recalculated {updated_count} attendance records to 9h/5h business rule.")
        return updated_count
    except Exception as exc:
        # Roll back on database failure and report zero updates
        session.rollback()
        log.error(f"Error during attendance records recalculation: {exc}")
        return 0
    finally:
        # Close session only if created locally by this function
        if not db_session:
            session.close()