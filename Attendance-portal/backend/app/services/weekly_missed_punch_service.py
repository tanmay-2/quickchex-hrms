"""
Weekly Missed Punch-In / Punch-Out Email Report Service.
Builds an isolated per-employee Excel sheet (.xlsx) for last week and emails
it ONLY to that respective employee.
"""
import io
from datetime import date, datetime, timedelta
from typing import Optional

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_api import _get_attendance_status_for_date
from app.services.email_service import send_email_with_attachment


def get_last_week_range(ref_date: Optional[date] = None) -> tuple[date, date]:
    """Return (last_monday, last_sunday) relative to ref_date."""
    today = ref_date or datetime.now().date()
    last_monday = today - timedelta(days=today.weekday() + 7)
    last_sunday = last_monday + timedelta(days=6)
    return last_monday, last_sunday


def _build_employee_week_excel(emp_name: str, rows: list[dict]) -> bytes:
    """Create a fresh in-memory .xlsx workbook containing only one employee's rows."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Last Week Attendance"

    headers = ["Employee Name", "Date", "Punch In", "Punch Out", "Status"]
    ws.append(headers)

    header_fill = PatternFill(start_color="4F46E5", end_color="4F46E5", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r in rows:
        ws.append([
            emp_name,
            r["date_str"],
            r["punch_in"],
            r["punch_out"],
            r["status"],
        ])

    for col_idx, width in enumerate([26, 16, 16, 16, 26], start=1):
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def send_weekly_missed_punch_emails(
    db: Session,
    target_emp_code: Optional[str] = None,
    override_to_email: Optional[str] = None,
    ref_date: Optional[date] = None,
    dry_run: bool = False,
    force_send_even_if_no_miss: bool = False,
) -> dict:
    """
    Generate and send per-employee last-week missed-punch emails with individual Excel attachments.
    When target_emp_code is set, ONLY that employee is processed (safe for single-user testing).
    """
    start_d, end_d = get_last_week_range(ref_date)

    if target_emp_code:
        profiles = db.execute(
            text("""
                SELECT emp_code, first_name, last_name, email, role, employment_status
                FROM profile_master
                WHERE UPPER(emp_code) = UPPER(:code)
            """),
            {"code": target_emp_code},
        ).mappings().all()
    else:
        profiles = db.execute(
            text("""
                SELECT emp_code, first_name, last_name, email, role, employment_status
                FROM profile_master
                WHERE COALESCE(LOWER(employment_status), '') NOT IN ('terminated', 'resigned', 'inactive', 'exited')
                  AND LOWER(COALESCE(role, '')) NOT IN ('admin')
                  AND email IS NOT NULL AND TRIM(email) <> ''
                ORDER BY emp_code
            """)
        ).mappings().all()

    sent = []
    skipped = []
    failed = []

    for p in profiles:
        emp_code = (p["emp_code"] or "").strip()
        emp_email = (override_to_email or p["email"] or "").strip()
        emp_name = f"{p['first_name'] or ''} {p['last_name'] or ''}".strip() or emp_code
        if not emp_code or not emp_email:
            skipped.append({"emp_code": emp_code, "reason": "missing_email"})
            continue

        week_rows = []
        missed_days = []
        cur = start_d
        while cur <= end_d:
            att = _get_attendance_status_for_date(db, emp_code, cur)
            st = att.get("status") or ""
            p_in = att.get("checkIn") or "—"
            p_out = att.get("checkOut") or "—"

            # Normalize non-working days
            if st in ("Weekly Off", "Holiday") or "Leave" in st:
                disp_in = st if p_in in ("—", "-", "") else p_in
                disp_out = st if p_out in ("—", "-", "") else p_out
                disp_status = st
            else:
                has_in = p_in not in ("—", "-", "")
                has_out = p_out not in ("—", "-", "")
                disp_in = p_in if has_in else "Missed"
                disp_out = p_out if has_out else "Missed"

                if not has_in and not has_out:
                    disp_status = "Missed Punch In & Out"
                    missed_days.append(f"{cur.strftime('%d %b %Y (%a)')} — Missed Punch In & Out")
                elif has_in and not has_out:
                    disp_status = "Missed Punch Out"
                    missed_days.append(f"{cur.strftime('%d %b %Y (%a)')} — Missed Punch Out")
                else:
                    disp_status = st or "Present"

            week_rows.append({
                "date_str": cur.strftime("%d-%m-%Y"),
                "punch_in": disp_in,
                "punch_out": disp_out,
                "status": disp_status,
            })
            cur += timedelta(days=1)

        if not missed_days and not force_send_even_if_no_miss:
            skipped.append({"emp_code": emp_code, "reason": "no_missed_punches"})
            continue

        xlsx_bytes = _build_employee_week_excel(emp_name, week_rows)
        filename = f"Attendance_{emp_code}_{start_d.strftime('%Y-%m-%d')}_to_{end_d.strftime('%Y-%m-%d')}.xlsx"
        subject = (
            f"Weekly Attendance Alert: Missed Punch Summary "
            f"({start_d.strftime('%d %b %Y')} - {end_d.strftime('%d %b %Y')})"
        )

        missed_list_html = "".join(f"<li>{m}</li>" for m in missed_days) if missed_days else "<li>No missed punches found (Test Summary)</li>"
        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background: #ffffff;">
            <h2 style="color: #4f46e5; margin-top: 0;">Weekly Attendance &amp; Missed Punch Summary</h2>
            <p style="color: #334155;">Hi <b>{emp_name}</b> ({emp_code}),</p>
            <p style="color: #334155;">
                For the week <b>{start_d.strftime('%d %b %Y')}</b> to <b>{end_d.strftime('%d %b %Y')}</b>,
                you have the following missed punch-in / punch-out days:
            </p>
            <ul style="color: #b91c1c; line-height: 1.7;">{missed_list_html}</ul>
            <p style="color: #334155;">
                Please find your individual attendance sheet attached for the full week.
                Kindly submit a regularization request on the HRMS portal if required.
            </p>
            <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;" />
            <p style="color: #94a3b8; font-size: 12px;">La Esfera HRMS &bull; Automated Attendance Notification</p>
        </div>
        """

        if dry_run:
            sent.append({"emp_code": emp_code, "email": emp_email, "missed_count": len(missed_days), "dry_run": True})
            continue

        ok = send_email_with_attachment(
            to_email=emp_email,
            subject=subject,
            html_body=html_body,
            attachment_bytes=xlsx_bytes,
            attachment_filename=filename,
        )
        if ok:
            sent.append({"emp_code": emp_code, "email": emp_email, "missed_count": len(missed_days), "filename": filename})
        else:
            failed.append({"emp_code": emp_code, "email": emp_email, "missed_count": len(missed_days)})

    return {
        "range": f"{start_d.isoformat()} to {end_d.isoformat()}",
        "sent": sent,
        "skipped": skipped,
        "failed": failed,
    }
