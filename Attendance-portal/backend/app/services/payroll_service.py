# ==============================================================================
# File: payroll_service.py
# Purpose: Core payroll engine for Quickchex HRMS. Handles salary breakdown
#          calculations, payroll profile setup, company payroll settings,
#          monthly payroll calculation with attendance/leave/regularization
#          integration, run finalization/reopening, intern conversion tracking,
#          payslip persistence, A4 PDF payslip rendering, and YTD portal data.
# Connected modules & tables:
#   - Modules: app.db.base.Base, pymupdf (fitz), assets/fonts/Poppins-*.ttf
#   - Tables:  profile_master, payroll_profiles, payroll_settings, payroll_runs,
#              payroll_records, payslips, attendance_{year}_{month},
#              regularizations, leave_requests, organization_calendar,
#              intern_conversion_records, notifications
# ==============================================================================

# Standard library, SQLAlchemy, and PDF rendering imports
import os  # File and directory path helpers
import logging  # Application logging for warnings and errors
from sqlalchemy import text  # Raw SQL query builder
from sqlalchemy.orm import Session  # Database session type
from datetime import date, datetime, timedelta  # Date and time utilities
import calendar  # Calendar month-length helpers
import io  # In-memory byte stream support
import json  # JSON serialization for stored exception lists
import functools  # Caching decorator for font path lookups

# Import PyMuPDF (newer package name pymupdf, fallback to legacy fitz)
try:
    import pymupdf as fitz
except ImportError:
    import fitz


# Module logger for payroll warnings and errors
logger = logging.getLogger("payroll_service")

# Flag to ensure Base.metadata.create_all runs only once per process
_tables_ready = False

# Ordered list of English month names used to map names to 1-12 indices
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
]


# Purpose: Return cached file paths for the four Poppins TTF font weights.
# Inputs: None.
# Outputs: Dict mapping 'reg', 'med', 'semi', and 'bold' to TTF file paths.
@functools.lru_cache(maxsize=1)
def _get_poppins_font_paths():
    """
    Returns the file paths for the four Poppins font files.
    The result is cached so the disk is only checked once, no matter how many
    payslip PDFs are generated in a single session.
    """
    # Resolve the assets/fonts folder relative to the app package directory
    fonts_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "fonts")
    return {
        "reg":  os.path.join(fonts_dir, "Poppins-Regular.ttf"),
        "med":  os.path.join(fonts_dir, "Poppins-Medium.ttf"),
        "semi": os.path.join(fonts_dir, "Poppins-SemiBold.ttf"),
        "bold": os.path.join(fonts_dir, "Poppins-Bold.ttf"),
    }


# Purpose: Ensure all SQLAlchemy-managed payroll tables exist in the database.
# Inputs: db (SQLAlchemy Session).
# Outputs: None (sets _tables_ready flag on success, logs on failure).
def init_payslips_table(db: Session):
    """Ensures payslips and payroll_profiles tables exist."""
    # Skip table creation if already verified during this server process
    global _tables_ready
    if _tables_ready:
        return
    # Create any missing database tables without altering existing ones
    try:
        from app.db.base import Base
        Base.metadata.create_all(bind=db.get_bind())
        _tables_ready = True
    except Exception as e:
        # Log database initialization errors without crashing the caller
        logger.error(f"Error initializing payroll tables: {e}")



# ==============================================================================
# SALARY CALCULATOR (Dividing total salary into simple parts)
# ==============================================================================
# Purpose: Split a monthly gross salary into standard earnings, statutory
#          deductions (PF, PT), take-home net pay, employer PF, and CTC.
# Inputs: monthly_gross (float), pf_applicable (bool), pf_wage_ceiling (float).
# Outputs: Dict containing earnings, PF/PT deductions, net_salary, employer_pf,
#          and total CTC.
# ==============================================================================
def calculate_salary_breakdown(monthly_gross: float, pf_applicable: bool = False, pf_wage_ceiling: float = 25000.0):
    # Clamp negative or None gross inputs to zero
    gross = max(0.0, float(monthly_gross or 0.0))
    
    # Basic Pay: 50% of monthly gross salary
    basic = round(gross * 0.50, 2)
    
    # House Rent Allowance (HRA): 25% of monthly gross salary
    hra = round(gross * 0.25, 2)
    
    # Special Allowance: remainder of gross after Basic and HRA
    special_allowance = max(0.0, round(gross - (basic + hra), 2))
    
    # Provident Fund (PF): 12% of PF wages using the 50% allowance-cap wage rule
    allowance_excess = max(0.0, round((hra + special_allowance) - (gross * 0.50), 2))
    statutory_wages = round(basic + allowance_excess, 2)
    # Apply the PF wage ceiling when a positive ceiling is configured
    pf_wages = round(min(statutory_wages, pf_wage_ceiling) if pf_wage_ceiling > 0 else statutory_wages, 2)
    pf_deduction = round(pf_wages * 0.12, 2) if pf_applicable else 0.0
    
    # Professional Tax (PT): Rs 200 for gross >= 15,000, Rs 175 for >= 10,000, else 0
    pt_deduction = 200.0 if gross >= 15000 else (175.0 if gross >= 10000 else 0.0)
    
    # Total employee deductions (PF + PT)
    total_deductions = round(pf_deduction + pt_deduction, 2)
    
    # Take-home Net Salary (clamped at zero)
    net_salary = max(0.0, round(gross - total_deductions, 2))
    
    # Employer matching PF contribution and total CTC
    employer_pf = round(pf_wages * 0.12, 2) if pf_applicable else 0.0
    employer_contributions = employer_pf
    ctc = round(gross + employer_contributions, 2)

    # Return all calculated salary components as a dictionary
    return {
        "basic_salary": basic,
        "hra": hra,
        "special_allowance": special_allowance,
        "gross_earnings": gross,
        "gross_salary": gross,
        "pf_applicable": pf_applicable,
        "pf_wages": pf_wages if pf_applicable else 0.0,
        "pf_deduction": pf_deduction,
        "pt_deduction": pt_deduction,
        "other_deductions": 0.0,
        "total_deductions": total_deductions,
        "net_salary": net_salary,
        "employer_pf": employer_pf,
        "employer_contributions": employer_contributions,
        "ctc": ctc
    }


# ==============================================================================
# SET UP EMPLOYEE SALARY (init_payroll_profile)
# ==============================================================================
# Purpose: Create or update an employee's row in payroll_profiles from either
#          monthly_gross or annual_ctc, or mark it 'Payroll Setup Required'.
# Inputs: db (Session), emp_code (str), monthly_gross (float|None),
#         annual_ctc (float|None), joining_date (date|None),
#         employment_type (str).
# Outputs: Dict with emp_code, status, and initialized salary fields.
# ==============================================================================
def init_payroll_profile(
    db: Session,
    emp_code: str,
    monthly_gross: float = None,
    annual_ctc: float = None,
    joining_date: date = None,
    employment_type: str = "Full-time"
) -> dict:
    """
    Sets up salary for a new employee.
    If no salary is given, it marks status as 'Payroll Setup Required'.
    """
    # Ensure payroll tables are initialized
    init_payslips_table(db)

    # Normalize employee code and bail out early if blank
    clean_code = str(emp_code or "").strip()
    if not clean_code:
        return {}

    # Check whether a payroll profile already exists for this employee
    existing = db.execute(
        text("SELECT * FROM payroll_profiles WHERE emp_code = :c"),
        {"c": clean_code}
    ).mappings().first()

    # Determine monthly gross from direct monthly input or annual CTC
    gross_val = 0.0
    has_salary = False
    
    if monthly_gross and float(monthly_gross) > 0:
        gross_val = float(monthly_gross)
        has_salary = True
    elif annual_ctc and float(annual_ctc) > 0:
        # Convert annual CTC to monthly gross by dividing by 12 and removing 6% employer PF factor
        gross_val = float(annual_ctc) / 12.0 / 1.06
        has_salary = True

    # Compute salary breakdown if salary was provided, otherwise initialize all fields to zero
    calc = calculate_salary_breakdown(gross_val) if has_salary else {
        "basic_salary": 0.0,
        "hra": 0.0,
        "special_allowance": 0.0,
        "gross_salary": 0.0,
        "pf_deduction": 0.0,
        "pt_deduction": 0.0,
        "other_deductions": 0.0,
        "total_deductions": 0.0,
        "net_salary": 0.0,
        "employer_pf": 0.0,
        "employer_contributions": 0.0,
        "ctc": 0.0
    }

    # Set configuration status and effective date
    status_str = "Configured" if has_salary else "Payroll Setup Required"
    eff_date = joining_date or date.today()

    # Update existing profile only if a salary was given; otherwise insert a new row
    if existing:
        if has_salary:
            db.execute(text("""
                UPDATE payroll_profiles
                SET basic_salary = :basic_salary,
                    hra = :hra,
                    special_allowance = :special_allowance,
                    gross_salary = :gross_salary,
                    pf_deduction = :pf_deduction,
                    pt_deduction = :pt_deduction,
                    other_deductions = :other_deductions,
                    net_salary = :net_salary,
                    employer_pf = :employer_pf,
                    employer_contributions = :employer_contributions,
                    ctc = :ctc,
                    status = :st,
                    effective_date = COALESCE(:eff, effective_date),
                    updated_at = CURRENT_TIMESTAMP
                WHERE emp_code = :c
            """), {"c": clean_code, "st": status_str, "eff": eff_date, **calc})
            db.commit()
    else:
        db.execute(text("""
            INSERT INTO payroll_profiles (
                emp_code, basic_salary, hra, special_allowance, gross_salary,
                pf_deduction, pt_deduction, other_deductions, net_salary,
                employer_pf, employer_contributions, ctc,
                pay_frequency, effective_date, status
            ) VALUES (
                :c, :basic_salary, :hra, :special_allowance, :gross_salary,
                :pf_deduction, :pt_deduction, :other_deductions, :net_salary,
                :employer_pf, :employer_contributions, :ctc,
                'Monthly', :eff, :st
            )
        """), {"c": clean_code, "eff": eff_date, "st": status_str, **calc})
        db.commit()

    # Return summary of the initialized or updated payroll profile
    return {"emp_code": clean_code, "status": status_str, **calc}


# ==============================================================================
# PAYROLL CONFIGURATION SETTINGS RETRIEVER
# ==============================================================================
# Purpose: Fetch global company payroll rules from payroll_settings, seeding a
#          default row if none exists and falling back to safe defaults on error.
# Inputs: db (SQLAlchemy Session).
# Outputs: Dict of company payroll settings.
# ==============================================================================
def get_payroll_settings(db: Session) -> dict:
    """Returns company payroll configuration rules from payroll_settings table."""
    try:
        # Query the primary configuration row from payroll_settings
        row = db.execute(text("SELECT * FROM payroll_settings ORDER BY id ASC LIMIT 1")).mappings().first()
        
        # Seed default company payroll rules if the table is empty
        if not row:
            db.execute(text("""
                INSERT INTO payroll_settings (
                    salary_day_basis, pt_enabled, pt_amount, pf_applicable, pf_wages_basis,
                    pf_employee_percent, pf_employer_percent, pf_wage_ceiling,
                    intern_eligibility_months, intern_conversion_mode, intern_paid_leave_enabled,
                    intern_paid_leave_quota, intern_unpaid_leave_enabled, employee_paid_leave_enabled,
                    weekly_off_paid, paid_holiday_paid, allow_negative_salary, updated_by
                ) VALUES (
                    'Calendar Days', TRUE, 200.00, FALSE, 'Basic + DA',
                    12.00, 12.00, 25000.00,
                    6, 'Manual HR Approval', FALSE,
                    0.0, TRUE, TRUE,
                    TRUE, TRUE, FALSE, 'System Init'
                )
            """))
            db.commit()
            row = db.execute(text("SELECT * FROM payroll_settings ORDER BY id ASC LIMIT 1")).mappings().first()
        
        return dict(row)
    except Exception as e:
        # Log DB error and return safe baseline defaults so payroll continues working
        logger.error(f"Error fetching payroll settings: {e}")
        return {
            "salary_day_basis": "Calendar Days",
            "pt_enabled": True,
            "pt_amount": 200.00,
            "pf_applicable": False,
            "pf_wages_basis": "Basic + DA",
            "pf_employee_percent": 12.00,
            "pf_employer_percent": 12.00,
            "pf_wage_ceiling": 25000.00,
            "intern_eligibility_months": 6,
            "intern_conversion_mode": "Manual HR Approval",
            "intern_paid_leave_enabled": False,
            "intern_paid_leave_quota": 0.0,
            "intern_unpaid_leave_enabled": True,
            "employee_paid_leave_enabled": True,
            "weekly_off_paid": True,
            "paid_holiday_paid": True,
            "allow_negative_salary": False
        }


# ==============================================================================
# PAYROLL CONFIGURATION SETTINGS UPDATER
# ==============================================================================
# Purpose: Update company-wide PT, PF, intern policy, and leave flags in
#          payroll_settings while preserving any omitted fields.
# Inputs: db (Session), payload (dict of updated settings), user_name (str).
# Outputs: Dict of the freshly committed payroll settings.
# ==============================================================================
def update_payroll_settings(db: Session, payload: dict, user_name: str = "Admin") -> dict:
    """Updates company payroll settings configured by HR/Admin."""
    # Load existing settings so omitted fields keep their current values
    current = get_payroll_settings(db)
    
    # Extract Professional Tax (PT) settings
    new_pt_enabled = payload.get("pt_enabled", current.get("pt_enabled", True))
    new_pt_amount = float(payload.get("pt_amount", current.get("pt_amount", 200.00)))
    
    # Extract Provident Fund (PF) settings
    new_pf_applicable = bool(payload.get("pf_applicable", current.get("pf_applicable", False)))
    new_pf_wages_basis = str(payload.get("pf_wages_basis", current.get("pf_wages_basis", "Basic + DA")))
    new_pf_emp_pct = float(payload.get("pf_employee_percent", current.get("pf_employee_percent", 12.00)))
    new_pf_empr_pct = float(payload.get("pf_employer_percent", current.get("pf_employer_percent", 12.00)))
    new_pf_ceiling = float(payload.get("pf_wage_ceiling", current.get("pf_wage_ceiling", 25000.00)))

    # Extract internship policy and conversion settings
    new_intern_eligibility = int(payload.get("intern_eligibility_months", current.get("intern_eligibility_months", 6)))
    new_intern_conv_mode = str(payload.get("intern_conversion_mode", current.get("intern_conversion_mode", "Manual HR Approval")))
    new_intern_paid_leave = bool(payload.get("intern_paid_leave_enabled", current.get("intern_paid_leave_enabled", False)))
    new_intern_paid_quota = float(payload.get("intern_paid_leave_quota", current.get("intern_paid_leave_quota", 0.0)))
    new_intern_unpaid = bool(payload.get("intern_unpaid_leave_enabled", current.get("intern_unpaid_leave_enabled", True)))
    
    # Extract leave payability and negative-salary policy flags
    new_emp_paid = bool(payload.get("employee_paid_leave_enabled", current.get("employee_paid_leave_enabled", True)))
    new_weekly_off = bool(payload.get("weekly_off_paid", current.get("weekly_off_paid", True)))
    new_paid_holiday = bool(payload.get("paid_holiday_paid", current.get("paid_holiday_paid", True)))
    new_allow_neg = bool(payload.get("allow_negative_salary", current.get("allow_negative_salary", False)))

    # Update the single configuration row in payroll_settings and record audit info
    db.execute(text("""
        UPDATE payroll_settings
        SET pt_enabled = :pt_en,
            pt_amount = :pt_amt,
            pf_applicable = :pf_app,
            pf_wages_basis = :pf_wb,
            pf_employee_percent = :pf_ep,
            pf_employer_percent = :pf_er,
            pf_wage_ceiling = :pf_wc,
            intern_eligibility_months = :intern_el,
            intern_conversion_mode = :intern_conv,
            intern_paid_leave_enabled = :intern_pl_en,
            intern_paid_leave_quota = :intern_pl_q,
            intern_unpaid_leave_enabled = :intern_upl,
            employee_paid_leave_enabled = :emp_pl,
            weekly_off_paid = :wo_paid,
            paid_holiday_paid = :hol_paid,
            allow_negative_salary = :allow_neg,
            updated_by = :up_by,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = (SELECT id FROM payroll_settings ORDER BY id ASC LIMIT 1)
    """), {
        "pt_en": new_pt_enabled,
        "pt_amt": new_pt_amount,
        "pf_app": new_pf_applicable,
        "pf_wb": new_pf_wages_basis,
        "pf_ep": new_pf_emp_pct,
        "pf_er": new_pf_empr_pct,
        "pf_wc": new_pf_ceiling,
        "intern_el": new_intern_eligibility,
        "intern_conv": new_intern_conv_mode,
        "intern_pl_en": new_intern_paid_leave,
        "intern_pl_q": new_intern_paid_quota,
        "intern_upl": new_intern_unpaid,
        "emp_pl": new_emp_paid,
        "wo_paid": new_weekly_off,
        "hol_paid": new_paid_holiday,
        "allow_neg": new_allow_neg,
        "up_by": user_name
    })
    db.commit()
    return get_payroll_settings(db)


# ==============================================================================
# CALENDAR DATE & MONTH UTILITY HELPERS
# ==============================================================================
# Purpose: Convert an English month name ('January'..'December') to a 1-12 integer.
# Inputs: month_name (str).
# Outputs: 1-based month integer (falls back to current month if invalid).
def get_month_index(month_name: str) -> int:
    """Converts English month name string ('January'..'December') to 1-based integer (1..12)."""
    try:
        # Add 1 because MONTH_NAMES is 0-indexed
        return MONTH_NAMES.index(month_name) + 1
    except ValueError:
        # Fall back to the current calendar month if the name is unrecognized
        return datetime.now().month


# Purpose: Return the exact number of calendar days in the given month and year.
# Inputs: month (str), year (int).
# Outputs: Integer count of days in that month (falls back to 30 on error).
def get_days_in_month(month: str, year: int) -> int:
    """
    Dynamically returns exact calendar days in the specified month and year
    (e.g., February 2024 returns 29, February 2026 returns 28).
    """
    m_idx = get_month_index(month)
    try:
        # calendar.monthrange returns (first_weekday, total_days_in_month)
        return calendar.monthrange(int(year), m_idx)[1]
    except Exception:
        return 30


# Purpose: Fetch or create the master payroll_runs row for a given month and year.
# Inputs: db (Session), month (str), year (int).
# Outputs: Dict representing the payroll_runs record.
def get_or_create_payroll_run(db: Session, month: str, year: int) -> dict:
    """Gets or initializes the PayrollRun master entry for the given month and year."""
    cal_days = get_days_in_month(month, year)
    # Look up existing payroll run for this month and year
    run = db.execute(
        text("SELECT * FROM payroll_runs WHERE month = :m AND year = :y"),
        {"m": month, "y": year}
    ).mappings().first()

    # Initialize a new Draft payroll run if none exists yet
    if not run:
        db.execute(text("""
            INSERT INTO payroll_runs (month, year, calendar_days, status, created_at, updated_at)
            VALUES (:m, :y, :cd, 'Draft', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        """), {"m": month, "y": year, "cd": cal_days})
        db.commit()
        run = db.execute(
            text("SELECT * FROM payroll_runs WHERE month = :m AND year = :y"),
            {"m": month, "y": year}
        ).mappings().first()
    return dict(run)


# ==============================================================================
# WORK OUT ONE EMPLOYEE'S SALARY FOR ONE MONTH (calculate_employee_payroll_data)
# ==============================================================================
# Purpose: Compute one employee's complete monthly payroll breakdown by
#          evaluating tenure proration, intern conversion status, day-by-day
#          attendance/leave/holiday payability, LOP deductions, PF/PT/statutory
#          deductions, net salary, and unresolved HR exceptions.
# Inputs: db (Session), emp (dict), settings (dict), month (str), year (int),
#         cal_days (int), month_num (int), period_start (date), period_end (date),
#         preloaded (dict|None of pre-queried attendance, leaves, regs, cal, conv).
# Outputs: Dict containing employee metadata, day counts, earnings, deductions,
#          net salary, record status, and exceptions list.
# ==============================================================================
def calculate_employee_payroll_data(
    db: Session,
    emp: dict,
    settings: dict,
    month: str,
    year: int,
    cal_days: int,
    month_num: int,
    period_start: date,
    period_end: date,
    preloaded: dict = None
) -> dict:
    """
    Core salary calculator function adhering strictly to prompt formulas:
    - Daily Salary = Monthly Salary ÷ Actual Calendar Days (Never permanently 30 or 31)
    - Attendance payability: Present=1.0, Half Day=0.5, Paid Leave=1.0, Weekly Off=1.0, Holiday=1.0, Absent=0, Unpaid Leave=0
    - Duplicate-Date protection: Each calendar date classified exactly once
    - LOP Days = Absent + Unpaid Leave + (Half Days * 0.5)
    - LOP Deduction = Daily Salary * LOP Days
    - Gross Earned = Monthly Salary - LOP Deduction
    - Professional Tax (PT): Configurable, checks pt_applicable
    - Net Salary = Gross Earned - PT - Other Deductions
    - Intern leave policy and 6-month conversion eligibility workflow
    """
    # Default to an empty preload bundle when called outside batch payroll runs
    if preloaded is None:
        preloaded = {}

    # Extract employee identity and job metadata
    emp_code = str(emp.get("emp_code") or "").strip()
    first_n = str(emp.get("first_name") or "")
    last_n = str(emp.get("last_name") or "")
    full_name = f"{first_n} {last_n}".strip() or emp_code
    dept = str(emp.get("department") or "Operations")
    desig = str(emp.get("designation") or "Employee")
    emp_type_raw = str(emp.get("employment_type") or "").strip()
    emp_status_raw = str(emp.get("employment_status") or "Active").strip()

    # Classify worker as Intern if "intern" appears in type, status, or designation
    is_intern = (
        "intern" in emp_type_raw.lower() or
        "intern" in emp_status_raw.lower() or
        "intern" in desig.lower()
    )
    worker_type = "Intern" if is_intern else "Regular Employee"

    # Parse joining date (supports date object or ISO date string)
    raw_join = emp.get("emp_join_date")
    join_d = None
    if raw_join:
        if isinstance(raw_join, date):
            join_d = raw_join
        elif isinstance(raw_join, str):
            try:
                join_d = date.fromisoformat(raw_join[:10])
            except Exception:
                pass

    # Parse exit / last working date (supports date object or ISO date string)
    raw_exit = emp.get("emp_effective_to") or emp.get("job_effective_to")
    exit_d = None
    if raw_exit:
        if isinstance(raw_exit, date):
            exit_d = raw_exit
        elif isinstance(raw_exit, str):
            try:
                exit_d = date.fromisoformat(raw_exit[:10])
            except Exception:
                pass

    # Look up any recorded HR intern conversion decision for this employee
    conv_map = preloaded.get("conv_map") or {}
    conversion_record = conv_map.get(emp_code)

    conversion_status = "N/A"
    conversion_effective_date = None
    mid_month_conversion = False

    # Evaluate internship tenure and conversion eligibility/status for interns
    if is_intern:
        eligibility_months = int(settings.get("intern_eligibility_months") or 6)
        months_completed = 0
        if join_d:
            # Count completed calendar months between joining date and period end
            months_completed = (period_end.year - join_d.year) * 12 + (period_end.month - join_d.month)
            if period_end.day < join_d.day:
                months_completed = max(0, months_completed - 1)

        # Apply existing HR conversion decision if present; otherwise report tenure progress
        if conversion_record:
            conv_decision = str(conversion_record.get("decision") or "Pending HR Review")
            conv_eff = conversion_record.get("effective_employee_date")
            conversion_status = conv_decision
            conversion_effective_date = conv_eff

            if conv_decision == "Converted" and conv_eff:
                if conv_eff <= period_start:
                    # Converted on or before month start: treat as regular employee all month
                    worker_type = "Regular Employee"
                    conversion_status = "Converted to Employee"
                elif period_start < conv_eff <= period_end:
                    # Converted mid-month: flag conversion date on the record
                    mid_month_conversion = True
                    conversion_status = f"Converted mid-month on {conv_eff.strftime('%d %b %Y')}"
            elif conv_decision == "Extended":
                ext_m = conversion_record.get("extension_months") or 0
                conversion_status = f"Extended Internship (+{ext_m} months)"
        else:
            if months_completed >= eligibility_months:
                conversion_status = "Eligible for Conversion (Pending HR Review)"
            else:
                conversion_status = f"Active Intern ({months_completed}/{eligibility_months} mos)"

    # Read configured compensation, PT eligibility, and other deductions
    gross_configured = float(emp.get("gross_salary") or 0.0)
    salary_configured = (gross_configured > 0)
    pt_applicable_val = bool(emp.get("pt_applicable") is not False and emp.get("pt_applicable_pm") is not False)
    other_ded_val = float(emp.get("other_deductions") or 0.0)

    # Collect HR action items / blocking payroll exceptions
    exceptions = []

    # Exception 1: missing salary or stipend setup
    if not salary_configured:
        exceptions.append({
            "type": "Salary Not Configured",
            "message": f"No active salary / stipend configuration found for {month} {year}.",
            "action": "Configure Salary"
        })

    # Exception 2: intern reached conversion eligibility without an HR decision
    if is_intern and "Eligible for Conversion" in conversion_status:
        exceptions.append({
            "type": "Conversion Eligibility Reached",
            "message": f"Intern has completed {settings.get('intern_eligibility_months', 6)} months. Pending HR review.",
            "action": "Review Conversion"
        })

    # Load daily attendance logs for this employee
    att_by_emp = preloaded.get("att_by_emp") or {}
    att_map = att_by_emp.get(emp_code, {})

    # Classify approved vs pending attendance regularization requests
    regs_by_emp = preloaded.get("regs_by_emp") or {}
    reg_rows = regs_by_emp.get(emp_code, [])

    approved_regs = set()  # Dates with an approved missed-punch fix
    has_pending_reg = False
    for r in reg_rows:
        ov = str(r.get("overall_status") or r.get("status") or "").upper()
        if ov in ("APPROVED", "APPROVED_ADMIN", "APPROVED_MANAGER"):
            approved_regs.add(r.get("target_date"))
        elif "PENDING" in ov:
            has_pending_reg = True

    # Exception 3: pending regularization requests affecting this month
    if has_pending_reg:
        exceptions.append({
            "type": "Unresolved Regularization",
            "message": "Employee has pending regularization request(s) for this month.",
            "action": "Review Regularization"
        })

    # Expand approved leave date ranges clipped to the current payroll month
    leaves_by_emp = preloaded.get("leaves_by_emp") or {}
    leave_rows = leaves_by_emp.get(emp_code, [])

    approved_leaves = {}  # Date -> leave record for approved leaves only
    has_pending_leave = False
    for lr in leave_rows:
        ov = str(lr.get("overall_status") or lr.get("status") or "").upper()
        if ov in ("APPROVED", "APPROVED_ADMIN", "APPROVED_MANAGER"):
            st_d = max(period_start, lr.get("start_date"))
            en_d = min(period_end, lr.get("end_date"))
            curr = st_d
            while curr <= en_d:
                approved_leaves[curr] = lr
                curr += timedelta(days=1)
        elif "PENDING" in ov:
            has_pending_leave = True

    # Exception 4: pending leave requests touching this month
    if has_pending_leave:
        exceptions.append({
            "type": "Unresolved Leave",
            "message": "Employee has pending leave application(s) for this month.",
            "action": "Review Leave"
        })

    # Load company holidays and weekly offs for the month
    org_cal = preloaded.get("org_cal") or {}

    # Compute per-day salary using exact calendar days in the month
    daily_salary = round(gross_configured / cal_days, 4) if cal_days > 0 and gross_configured > 0 else 0.0

    # Initialize attendance day counters
    eligible_days = 0
    present_days = 0.0
    half_days = 0.0
    paid_leave_days = 0.0
    unpaid_leave_days = 0.0
    weekly_off_days = 0.0
    holiday_days = 0.0
    absent_days = 0.0

    # Track intern paid-leave quota usage across the month
    intern_paid_leave_used = 0.0
    intern_pl_enabled = bool(settings.get("intern_paid_leave_enabled", False))
    intern_pl_quota = float(settings.get("intern_paid_leave_quota", 0.0))

    # ==========================================================================
    # STEP-BY-STEP CALENDAR DAY EVALUATION (Duplicate-Date Safe)
    # ==========================================================================
    # Classify every day of the month once using priority order:
    # Tenure check -> Approved Regularization -> Approved Leave -> Attendance
    # Punch -> Organization Calendar -> Weekend -> Unmarked (Absent/Scheduled).
    # ==========================================================================
    today = date.today()
    for d in range(1, cal_days + 1):
        cur_date = date(year, month_num, d)

        # Skip dates before employee joined or after last working date
        if join_d and cur_date < join_d:
            continue
        if exit_d and cur_date > exit_d:
            continue

        eligible_days += 1

        # Priority 1: Approved Regularization counts as a full present day
        if cur_date in approved_regs:
            present_days += 1.0
            continue

        # Priority 2: Approved Leave (apply intern quota or LWP category rules)
        if cur_date in approved_leaves:
            l_info = approved_leaves[cur_date]
            cat_name = str(l_info.get("category") or "").lower()

            if is_intern:
                if intern_pl_enabled and intern_paid_leave_used < intern_pl_quota:
                    paid_leave_days += 1.0
                    intern_paid_leave_used += 1.0
                else:
                    unpaid_leave_days += 1.0
            else:
                if "unpaid" in cat_name or "lwp" in cat_name or "loss of pay" in cat_name:
                    unpaid_leave_days += 1.0
                else:
                    paid_leave_days += 1.0
            continue

        # Priority 3: Recorded Attendance Punch status
        if cur_date in att_map:
            att = att_map[cur_date]
            st = str(att.get("status") or "").strip()
            if st in ("Present", "Punched In"):
                present_days += 1.0
            elif st == "Half Day":
                half_days += 1.0
            elif st == "Absent":
                absent_days += 1.0
            elif st == "Leave":
                unpaid_leave_days += 1.0
            else:
                absent_days += 1.0
            continue

        # Priority 4: Organization Calendar holiday or weekly off
        if cur_date in org_cal:
            c_info = org_cal[cur_date]
            c_status = str(c_info.get("status") or "").upper()
            if c_status == "HOLIDAY":
                holiday_days += 1.0
            elif c_status == "WEEKLY_OFF":
                weekly_off_days += 1.0
            else:
                weekly_off_days += 1.0
            continue

        # Priority 5: Standard Saturday/Sunday weekend off
        if cur_date.weekday() in (5, 6):
            weekly_off_days += 1.0
            continue

        # Priority 6: Unmarked weekday (past dates are Absent; future dates are scheduled Present)
        if cur_date <= today:
            absent_days += 1.0
        else:
            present_days += 1.0

    # ==========================================================================
    # PAYROLL DEDUCTION & EARNINGS FORMULAS
    # ==========================================================================
    # Sum payable days and Loss-of-Pay (LOP) days including tenure proration
    paid_equivalent_days = present_days + (half_days * 0.5) + paid_leave_days + weekly_off_days + holiday_days
    lop_days = absent_days + unpaid_leave_days + (half_days * 0.5)

    unearned_days = max(0, cal_days - eligible_days)
    total_lop_effect = lop_days + unearned_days

    # Compute LOP monetary deduction and earned gross salary
    lop_deduction = round(daily_salary * total_lop_effect, 2)
    gross_earned_salary = max(0.0, round(gross_configured - lop_deduction, 2))

    # Resolve fixed salary components from payroll profile or fallback 50/25/25 split
    prof_basic = float(emp.get("basic_salary") or 0.0)
    prof_hra = float(emp.get("hra") or 0.0)
    prof_special = float(emp.get("special_allowance") or 0.0)

    if gross_configured > 0:
        if prof_basic > 0:
            fixed_basic = prof_basic
            fixed_hra = prof_hra
            fixed_flexi = prof_special if prof_special > 0 else max(0.0, round(gross_configured - fixed_basic - fixed_hra, 2))
        else:
            fixed_basic = round(gross_configured * 0.50, 2)
            fixed_hra = round(gross_configured * 0.25, 2)
            fixed_flexi = round(gross_configured - fixed_basic - fixed_hra, 2)
    else:
        fixed_basic = 0.0
        fixed_hra = 0.0
        fixed_flexi = 0.0

    fixed_gross = gross_configured

    # Prorate each fixed salary component by paid days ratio
    earned_ratio = (paid_equivalent_days / cal_days) if cal_days > 0 else 0.0
    earn_basic = round(fixed_basic * earned_ratio, 2)
    earn_hra = round(fixed_hra * earned_ratio, 2)
    earn_flexi = round(fixed_flexi * earned_ratio, 2)
    earn_gross = gross_earned_salary

    # Compute PF wages and employee PF deduction using the 50% allowance-excess wage rule
    company_pf_applicable = bool(settings.get("pf_applicable", False))
    emp_pf_applicable = bool(emp.get("pf_applicable", False)) if "pf_applicable" in emp else False

    allowance_total = round(fixed_hra + fixed_flexi, 2)
    allowance_limit = round(fixed_gross * 0.50, 2)
    wage_excess = max(0.0, round(allowance_total - allowance_limit, 2))
    statutory_fixed_wages = round(fixed_basic + wage_excess, 2)
    statutory_earned_wages = round(statutory_fixed_wages * earned_ratio, 2)

    pf_wages = 0.00
    pf_val = 0.00
    if company_pf_applicable and emp_pf_applicable and gross_configured > 0:
        pf_basis = str(settings.get("pf_wages_basis", "Basic + DA"))
        pf_pct = float(settings.get("pf_employee_percent", 12.00))
        pf_ceiling = float(settings.get("pf_wage_ceiling", 25000.00))
        base_wages = statutory_earned_wages if pf_basis == "Basic + DA" else earn_gross
        pf_wages = round(min(base_wages, pf_ceiling) if pf_ceiling > 0 else base_wages, 2)
        pf_val = round(pf_wages * (pf_pct / 100.0), 2)
    else:
        pf_wages = 0.00
        pf_val = 0.00

    # Read other statutory deductions (ESIC, TDS, LWF) and arrears additions
    esic_val = float(emp.get("esic_deduction") or emp.get("esic") or 0.0)
    tds_val = float(emp.get("tds_deduction") or emp.get("tds") or 0.0)
    lwf_val = float(emp.get("lwf_deduction") or emp.get("lwf") or 0.0)
    arrears_val = float(emp.get("arrears") or 0.0)

    # Apply Professional Tax (PT) when enabled globally and for the employee
    pt_deduction = 0.00
    pt_enabled = bool(settings.get("pt_enabled", True))
    if pt_enabled and pt_applicable_val and gross_configured > 0:
        pt_amount_conf = float(settings.get("pt_amount", 200.00))
        pt_deduction = pt_amount_conf

    # Calculate total deductions and net salary; flag negative net pay unless allowed
    total_statutory_deductions = round(pt_deduction + pf_val + esic_val + tds_val + lwf_val + other_ded_val, 2)
    net_salary = round(earn_gross - total_statutory_deductions + arrears_val, 2)
    if net_salary < 0:
        if not bool(settings.get("allow_negative_salary", False)):
            exceptions.append({
                "type": "Negative Net Salary",
                "message": f"Deductions (₹{total_statutory_deductions:.2f}) exceed gross earnings (₹{earn_gross:.2f}).",
                "action": "Admin Review Required"
            })
            net_salary = 0.00

    # Determine final record status based on salary setup and open exceptions
    record_status = "Calculated"
    if not salary_configured:
        record_status = "Salary Not Configured"
    elif len(exceptions) > 0:
        record_status = "Action Required"
    else:
        record_status = "Payroll Ready"

    # Return unified payload with both camelCase (UI) and snake_case (backend) keys
    return {
        "emp_code": emp_code,
        "employeeId": emp_code,
        "employeeName": full_name,
        "name": full_name,
        "department": dept,
        "designation": desig,
        "workerType": worker_type,
        "worker_type": worker_type,
        "employmentStatus": emp_status_raw,
        "joiningDate": join_d.strftime("%d %b %Y") if join_d else "—",
        "joining_date": str(join_d or ""),
        "lastWorkingDate": exit_d.strftime("%d %b %Y") if exit_d else "—",
        "last_working_date": str(exit_d or ""),
        "conversionStatus": conversion_status,
        "conversion_status": conversion_status,
        "conversionDate": str(conversion_effective_date or ""),
        "monthlyCompensation": gross_configured,
        "monthlySalary": gross_configured,
        "gross_salary": gross_configured,
        "calendarDays": cal_days,
        "calendar_days": cal_days,
        "eligibleDays": eligible_days,
        "dailySalary": round(daily_salary, 2),
        "daily_salary": round(daily_salary, 2),
        "dailySalaryPrecise": daily_salary,
        "presentDays": present_days,
        "present_days": present_days,
        "halfDays": half_days,
        "half_days": half_days,
        "paidLeaveDays": paid_leave_days,
        "paid_leave": paid_leave_days,
        "unpaidLeaveDays": unpaid_leave_days,
        "unpaid_leave": unpaid_leave_days,
        "leaveTaken": round(paid_leave_days + unpaid_leave_days, 1),
        "weeklyOffDays": weekly_off_days,
        "weekly_off_days": weekly_off_days,
        "holidayDays": holiday_days,
        "holiday_days": holiday_days,
        "absentDays": absent_days,
        "absent_days": absent_days,
        "paidEquivalentDays": paid_equivalent_days,
        "paid_equivalent_days": paid_equivalent_days,
        "lopDays": lop_days,
        "lop_days": lop_days,
        "lopDeduction": lop_deduction,
        "lop_deduction": lop_deduction,
        "grossEarnedSalary": gross_earned_salary,
        "grossSalary": gross_earned_salary,
        "gross_earnings": gross_earned_salary,
        
        # Detailed Salary Breakdown (Company Spreadsheet Structure)
        "fixedGrossSalary": fixed_gross,
        "basicSalary": fixed_basic,
        "basic_salary": fixed_basic,
        "hra": fixed_hra,
        "flexiAllowance": fixed_flexi,
        "special_allowance": fixed_flexi,
        "earnBasic": earn_basic,
        "earn_basic": earn_basic,
        "earnHra": earn_hra,
        "earn_hra": earn_hra,
        "earnOtherAllo": earn_flexi,
        "earn_special_allowance": earn_flexi,
        "earnGross": earn_gross,
        "statutoryWages": statutory_earned_wages,
        "wageRuleExcess": wage_excess,
        
        # Deductions & Adjustments
        "pfWages": pf_wages,
        "pf_wages": pf_wages,
        "pfDeduction": pf_val,
        "pf_deduction": pf_val,
        "pfApplicable": company_pf_applicable and emp_pf_applicable,
        "pf_applicable": company_pf_applicable and emp_pf_applicable,
        "pfExplanation": "PF is currently not applicable according to company payroll configuration." if not (company_pf_applicable and emp_pf_applicable) else f"PF calculated at {settings.get('pf_employee_percent', 12)}% of PF wages (basic + allowances above half of the salary), up to the PF wage limit.",
        "esicDeduction": esic_val,
        "esic_deduction": esic_val,
        "ptApplicable": pt_applicable_val,
        "pt_applicable": pt_applicable_val,
        "ptDeducted": pt_deduction,
        "pt_deduction": pt_deduction,
        "lwfDeduction": lwf_val,
        "lwf_deduction": lwf_val,
        "tdsDeduction": tds_val,
        "tds_deduction": tds_val,
        "leaveDeduction": lop_deduction,
        "otherDeductions": other_ded_val,
        "other_deductions": other_ded_val,
        "arrears": arrears_val,
        
        "netSalary": net_salary,
        "salaryCredited": net_salary,
        "finalAmountCredited": net_salary,
        "status": record_status,
        "exceptions": exceptions,
        "hasExceptions": len(exceptions) > 0,
        "month": month,
        "year": year
    }


# ==============================================================================
# COMPREHENSIVE MONTHLY PAYROLL ENGINE (get_all_payroll_records)
# ==============================================================================
# Purpose: Coordinate company-wide monthly payroll calculation by batch-loading
#          employee profiles, attendance, leaves, regularizations, holidays, and
#          intern conversions, computing/reusing records, persisting results to
#          payroll_records, filtering rows for UI queries, and updating KPIs.
# Inputs: db (Session), search (str), month (str), year (str), department (str),
#         status (str), worker_type (str), has_exceptions (str),
#         force_recalculate (bool).
# Outputs: Dict with filtered records ('records'/'items'/'data'), 'summary'
#          KPIs, 'run' metadata, and 'settings'.
# ==============================================================================
def get_all_payroll_records(
    db: Session,
    search: str = "",
    month: str = "",
    year: str = "",
    department: str = "",
    status: str = "",
    worker_type: str = "",
    has_exceptions: str = "",
    force_recalculate: bool = False
) -> dict:
    """
    Comprehensive dynamic monthly payroll engine:
    - Calculates calendar days dynamically (Leap year logic verified)
    - Integrates attendance, regularizations, leaves, holidays
    - Identifies exceptions (missing salary, negative salary, unresolved items)
    - Computes dynamic KPIs for dashboard
    - Reconciles totals: Gross - LOP - PT - Other Deductions = Net Payroll
    """
    # Ensure required payroll tables exist
    init_payslips_table(db)

    # Resolve target month and year (default to current month/year if invalid)
    now = datetime.now()
    month_str = str(month).strip() if month is not None else ""
    sel_month = month_str if month_str in MONTH_NAMES else MONTH_NAMES[now.month - 1]
    sel_year = int(year) if year and str(year).isdigit() else now.year
    
    # Compute exact calendar days and period date bounds for the selected month
    cal_days = get_days_in_month(sel_month, sel_year)
    m_idx = get_month_index(sel_month)
    period_start = date(sel_year, m_idx, 1)
    period_end = date(sel_year, m_idx, cal_days)

    # Load global payroll settings and the month's payroll_runs status (Draft vs Finalized)
    settings = get_payroll_settings(db)
    run = get_or_create_payroll_run(db, sel_month, sel_year)
    run_status = run.get("status") or "Draft"

    # Fetch all employees joined with their configured payroll_profiles
    query = text("""
        SELECT p.emp_code, p.first_name, p.last_name, p.department, p.designation,
               p.employment_type, p.employment_status, p.emp_join_date, p.emp_effective_to,
               p.job_effective_to, p.pt_applicable as pt_applicable_pm,
               pp.id as profile_id, pp.gross_salary, pp.basic_salary, pp.hra, pp.special_allowance,
               pp.pf_applicable, pp.pf_deduction, pp.pt_deduction, pp.other_deductions, pp.pt_applicable,
               pp.tds, pp.lwf, pp.arrears, pp.esic,
               pp.status as payroll_profile_status
        FROM profile_master p
        LEFT JOIN payroll_profiles pp ON p.emp_code = pp.emp_code
        ORDER BY p.emp_code ASC
    """)
    emp_rows = db.execute(query).mappings().all()

    # Preload generated payslips for this month to mark payslip status on records
    ps_rows = db.execute(
        text("SELECT * FROM payslips WHERE month = :m AND year = :y"),
        {"m": sel_month, "y": sel_year}
    ).mappings().all()
    ps_map = {r["emp_code"]: r for r in ps_rows}

    # Preload saved payroll_records only when the month is Finalized and not recalculated
    rec_map = {}
    if run_status == "Finalized" and not force_recalculate:
        rec_rows = db.execute(
            text("SELECT * FROM payroll_records WHERE month = :m AND year = :y"),
            {"m": sel_month, "y": sel_year}
        ).mappings().all()
        rec_map = {r["emp_code"]: r for r in rec_rows}

    # Preload monthly attendance from dynamic table attendance_YYYY_MM if it exists
    att_table = f"attendance_{sel_year}_{m_idx:02d}"
    att_by_emp = {}
    table_exists = False
    try:
        table_exists = bool(db.execute(
            text("SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t)"),
            {"t": att_table}
        ).scalar())
    except Exception:
        table_exists = False

    if table_exists:
        try:
            ar_rows = db.execute(text(f"""
                SELECT emp_code, date, status, hours_completed, punch_in_time, punch_out_time
                FROM {att_table}
            """)).mappings().all()
            # Index attendance rows by emp_code -> date for O(1) lookup
            for ar in ar_rows:
                ec = str(ar.get("emp_code") or "").strip()
                d_val = ar.get("date")
                if ec and d_val:
                    if ec not in att_by_emp:
                        att_by_emp[ec] = {}
                    att_by_emp[ec][d_val] = ar
        except Exception as e:
            logger.warning(f"Error reading {att_table}: {e}")

    # Preload regularization requests within the target month
    regs_by_emp = {}
    try:
        reg_rows = db.execute(text("""
            SELECT emp_code, target_date, status, overall_status
            FROM regularizations
            WHERE target_date >= :s AND target_date <= :e
        """), {"s": period_start, "e": period_end}).mappings().all()
        for r in reg_rows:
            ec = str(r.get("emp_code") or "").strip()
            if ec not in regs_by_emp:
                regs_by_emp[ec] = []
            regs_by_emp[ec].append(r)
    except Exception as e:
        logger.warning(f"Error reading regularizations: {e}")

    # Preload leave requests overlapping the target month
    leaves_by_emp = {}
    try:
        leave_rows = db.execute(text("""
            SELECT emp_code, category, start_date, end_date, total_days, status, overall_status, has_half_days
            FROM leave_requests
            WHERE start_date <= :e AND end_date >= :s
        """), {"s": period_start, "e": period_end}).mappings().all()
        for lr in leave_rows:
            ec = str(lr.get("emp_code") or "").strip()
            if ec not in leaves_by_emp:
                leaves_by_emp[ec] = []
            leaves_by_emp[ec].append(lr)
    except Exception as e:
        logger.warning(f"Error reading leave_requests: {e}")

    # Preload organization holidays and weekly offs for the month
    org_cal = {}
    try:
        cal_rows = db.execute(text("""
            SELECT date, status, holiday_name
            FROM organization_calendar
            WHERE date >= :s AND date <= :e
        """), {"s": period_start, "e": period_end}).mappings().all()
        org_cal = {cr.get("date"): cr for cr in cal_rows}
    except Exception as e:
        logger.warning(f"Error reading organization_calendar: {e}")

    # Preload intern conversion decisions keyed by employee code
    conv_map = {}
    try:
        conv_rows = db.execute(text("SELECT * FROM intern_conversion_records ORDER BY id ASC")).mappings().all()
        conv_map = {r["emp_code"]: r for r in conv_rows}
    except Exception as e:
        logger.warning(f"Error reading intern_conversion_records: {e}")

    # Bundle preloaded maps to avoid N+1 queries inside per-employee calculation
    preloaded = {
        "att_by_emp": att_by_emp,
        "regs_by_emp": regs_by_emp,
        "leaves_by_emp": leaves_by_emp,
        "org_cal": org_cal,
        "conv_map": conv_map
    }

    records = []
    rows_to_save = []

    # Compute or load the monthly payroll record for each employee
    for er in emp_rows:
        emp_code = str(er.get("emp_code") or "").strip()
        if not emp_code:
            continue

        # Reuse persisted record if run is Finalized and recalculation was not forced
        if run_status == "Finalized" and not force_recalculate and emp_code in rec_map:
            pr = rec_map[emp_code]
            exc_list = []
            # Parse JSON-serialized exceptions back into a list
            if pr.get("exceptions"):
                try:
                    exc_list = json.loads(pr.get("exceptions"))
                except Exception:
                    exc_list = [{"type": "Exception", "message": pr.get("exceptions"), "action": "Review"}]

            item = {
                "id": f"rec-{emp_code}-{sel_month}-{sel_year}",
                "employeeId": emp_code,
                "emp_code": emp_code,
                "employeeName": pr.get("employee_name") or emp_code,
                "name": pr.get("employee_name") or emp_code,
                "department": pr.get("department") or "Operations",
                "designation": pr.get("designation") or "Employee",
                "workerType": pr.get("worker_type") or "Regular Employee",
                "worker_type": pr.get("worker_type") or "Regular Employee",
                "employmentStatus": pr.get("employment_status") or "Active",
                "joiningDate": str(pr.get("joining_date") or "—"),
                "conversionStatus": pr.get("conversion_status") or "N/A",
                "monthlyCompensation": float(pr.get("monthly_compensation") or 0.0),
                "monthlySalary": float(pr.get("monthly_compensation") or 0.0),
                "calendarDays": pr.get("calendar_days") or cal_days,
                "eligibleDays": pr.get("eligible_days") or cal_days,
                "dailySalary": float(pr.get("daily_salary") or 0.0),
                "presentDays": float(pr.get("present_days") or 0.0),
                "halfDays": float(pr.get("half_days") or 0.0),
                "paidLeaveDays": float(pr.get("paid_leave_days") or 0.0),
                "unpaidLeaveDays": float(pr.get("unpaid_leave_days") or 0.0),
                "weeklyOffDays": float(pr.get("weekly_off_days") or 0.0),
                "holidayDays": float(pr.get("holiday_days") or 0.0),
                "absentDays": float(pr.get("absent_days") or 0.0),
                "paidEquivalentDays": float(pr.get("paid_equivalent_days") or 0.0),
                "lopDays": float(pr.get("lop_days") or 0.0),
                "lopDeduction": float(pr.get("lop_deduction") or 0.0),
                "grossEarnedSalary": float(pr.get("gross_earned_salary") or 0.0),
                "grossSalary": float(pr.get("gross_earned_salary") or 0.0),
                # Detailed Breakdown
                "fixedGrossSalary": float(pr.get("monthly_compensation") or 0.0),
                "basicSalary": float(pr.get("basic_salary") or 0.0),
                "hra": float(pr.get("hra") or 0.0),
                "flexiAllowance": float(pr.get("special_allowance") or 0.0),
                "earnBasic": float(pr.get("earn_basic") or 0.0),
                "earnHra": float(pr.get("earn_hra") or 0.0),
                "earnOtherAllo": float(pr.get("earn_special_allowance") or 0.0),
                "earnGross": float(pr.get("gross_earned_salary") or 0.0),
                "pfWages": float(pr.get("basic_salary") or 0.0) if float(pr.get("pf_deduction") or 0.0) > 0 else 0.0,
                "pfDeduction": float(pr.get("pf_deduction") or 0.0),
                "esicDeduction": float(pr.get("esic_deduction") or 0.0),
                "tdsDeduction": float(pr.get("tds_deduction") or 0.0),
                "lwfDeduction": float(pr.get("lwf_deduction") or 0.0),
                "leaveDeduction": float(pr.get("lop_deduction") or 0.0),
                "leaveTaken": float((pr.get("paid_leave_days") or 0) + (pr.get("unpaid_leave_days") or 0)),
                "arrears": float(pr.get("arrears") or 0.0),

                "ptDeducted": float(pr.get("pt_deduction") or 0.0),
                "otherDeductions": float(pr.get("other_deductions") or 0.0),
                "netSalary": float(pr.get("net_salary") or 0.0),
                "salaryCredited": float(pr.get("net_salary") or 0.0),
                "finalAmountCredited": float(pr.get("net_salary") or 0.0),
                "status": pr.get("status") or "Finalized",
                "exceptions": exc_list,
                "hasExceptions": len(exc_list) > 0,
                "payslipGenerated": (emp_code in ps_map),
                "payslipId": ps_map[emp_code]["id"] if emp_code in ps_map else None,
                "month": sel_month,
                "year": sel_year
            }
        else:
            # Recalculate fresh salary numbers for open Draft months (or forced recalculation)
            calc_item = calculate_employee_payroll_data(
                db=db,
                emp=dict(er),
                settings=settings,
                month=sel_month,
                year=sel_year,
                cal_days=cal_days,
                month_num=m_idx,
                period_start=period_start,
                period_end=period_end,
                preloaded=preloaded
            )

            # Queue row for batch UPSERT into payroll_records after the loop
            exc_json = json.dumps(calc_item["exceptions"]) if calc_item["exceptions"] else None

            rows_to_save.append({
                "m": sel_month,
                "y": sel_year,
                "ec": emp_code,
                "en": calc_item["employeeName"],
                "dept": calc_item["department"],
                "desig": calc_item["designation"],
                "wt": calc_item["workerType"],
                "es": calc_item["employmentStatus"],
                "jd": er.get("emp_join_date"),
                "cs": calc_item["conversionStatus"],
                "mc": calc_item["monthlyCompensation"],
                "cd": cal_days,
                "ed": calc_item["eligibleDays"],
                "ds": calc_item["dailySalary"],
                "pd": calc_item["presentDays"],
                "hd": calc_item["halfDays"],
                "pld": calc_item["paidLeaveDays"],
                "upld": calc_item["unpaidLeaveDays"],
                "wod": calc_item["weeklyOffDays"],
                "hold": calc_item["holidayDays"],
                "ad": calc_item["absentDays"],
                "ped": calc_item["paidEquivalentDays"],
                "ld": calc_item["lopDays"],
                "lded": calc_item["lopDeduction"],
                "ges": calc_item["grossEarnedSalary"],
                "bs": calc_item["basicSalary"],
                "hra": calc_item["hra"],
                "sa": calc_item["flexiAllowance"],
                "eb": calc_item["earnBasic"],
                "ehra": calc_item["earnHra"],
                "esa": calc_item["earnOtherAllo"],
                "pfa": calc_item["pfApplicable"],
                "pfw": calc_item["pfWages"],
                "pf": calc_item["pfDeduction"],
                "esic": calc_item["esicDeduction"],
                "tds": calc_item["tdsDeduction"],
                "lwf": calc_item["lwfDeduction"],
                "arr": calc_item["arrears"],
                "pta": calc_item["ptApplicable"],
                "ptd": calc_item["ptDeducted"],
                "od": calc_item["otherDeductions"],
                "ns": calc_item["netSalary"],
                "st": calc_item["status"],
                "exc": exc_json
            })

            # Attach record identifier and payslip metadata
            calc_item["id"] = f"rec-{emp_code}-{sel_month}-{sel_year}"
            calc_item["payslipGenerated"] = (emp_code in ps_map)
            calc_item["payslipId"] = ps_map[emp_code]["id"] if emp_code in ps_map else None
            item = calc_item

        records.append(item)

    # Batch UPSERT recalculated payroll_records in one round trip
    if rows_to_save:
        db.execute(text("""
            INSERT INTO payroll_records (
                month, year, emp_code, employee_name, department, designation,
                worker_type, employment_status, joining_date, conversion_status,
                monthly_compensation, calendar_days, eligible_days, daily_salary,
                present_days, half_days, paid_leave_days, unpaid_leave_days,
                weekly_off_days, holiday_days, absent_days, paid_equivalent_days,
                lop_days, lop_deduction, gross_earned_salary,
                basic_salary, hra, special_allowance,
                earn_basic, earn_hra, earn_special_allowance,
                pf_applicable, pf_wages, pf_deduction, esic_deduction, tds_deduction, lwf_deduction, arrears,
                pt_applicable, pt_deduction, other_deductions, net_salary, status, exceptions, updated_at
            ) VALUES (
                :m, :y, :ec, :en, :dept, :desig,
                :wt, :es, :jd, :cs,
                :mc, :cd, :ed, :ds,
                :pd, :hd, :pld, :upld,
                :wod, :hold, :ad, :ped,
                :ld, :lded, :ges,
                :bs, :hra, :sa,
                :eb, :ehra, :esa,
                :pfa, :pfw, :pf, :esic, :tds, :lwf, :arr,
                :pta, :ptd, :od, :ns, :st, :exc, CURRENT_TIMESTAMP
            )
            ON CONFLICT (emp_code, month, year) DO UPDATE SET
                employee_name = EXCLUDED.employee_name,
                department = EXCLUDED.department,
                designation = EXCLUDED.designation,
                worker_type = EXCLUDED.worker_type,
                employment_status = EXCLUDED.employment_status,
                conversion_status = EXCLUDED.conversion_status,
                monthly_compensation = EXCLUDED.monthly_compensation,
                calendar_days = EXCLUDED.calendar_days,
                eligible_days = EXCLUDED.eligible_days,
                daily_salary = EXCLUDED.daily_salary,
                present_days = EXCLUDED.present_days,
                half_days = EXCLUDED.half_days,
                paid_leave_days = EXCLUDED.paid_leave_days,
                unpaid_leave_days = EXCLUDED.unpaid_leave_days,
                weekly_off_days = EXCLUDED.weekly_off_days,
                holiday_days = EXCLUDED.holiday_days,
                absent_days = EXCLUDED.absent_days,
                paid_equivalent_days = EXCLUDED.paid_equivalent_days,
                lop_days = EXCLUDED.lop_days,
                lop_deduction = EXCLUDED.lop_deduction,
                gross_earned_salary = EXCLUDED.gross_earned_salary,
                basic_salary = EXCLUDED.basic_salary,
                hra = EXCLUDED.hra,
                special_allowance = EXCLUDED.special_allowance,
                earn_basic = EXCLUDED.earn_basic,
                earn_hra = EXCLUDED.earn_hra,
                earn_special_allowance = EXCLUDED.earn_special_allowance,
                pf_applicable = EXCLUDED.pf_applicable,
                pf_wages = EXCLUDED.pf_wages,
                pf_deduction = EXCLUDED.pf_deduction,
                esic_deduction = EXCLUDED.esic_deduction,
                tds_deduction = EXCLUDED.tds_deduction,
                lwf_deduction = EXCLUDED.lwf_deduction,
                arrears = EXCLUDED.arrears,
                pt_applicable = EXCLUDED.pt_applicable,
                pt_deduction = EXCLUDED.pt_deduction,
                other_deductions = EXCLUDED.other_deductions,
                net_salary = EXCLUDED.net_salary,
                status = EXCLUDED.status,
                exceptions = EXCLUDED.exceptions,
                updated_at = CURRENT_TIMESTAMP;
        """), rows_to_save)

    db.commit()

    # Apply UI query filters (search, department, worker_type, status, has_exceptions)
    filtered_records = []
    for r in records:
        if search:
            st = search.strip().lower()
            if st not in r["employeeName"].lower() and st not in r["employeeId"].lower() and st not in r["department"].lower():
                continue

        if department and department.strip() and department.strip() != "—" and department.strip() != "All":
            if r["department"].lower() != department.strip().lower():
                continue

        if worker_type and worker_type.strip() and worker_type.strip() != "All":
            if r["workerType"].lower() != worker_type.strip().lower():
                continue

        if status and status.strip() and status.strip() != "All":
            st_filter = status.strip().lower()
            if st_filter not in r["status"].lower():
                continue

        if has_exceptions:
            if has_exceptions.lower() in ("true", "1", "yes") and not r["hasExceptions"]:
                continue
            elif has_exceptions.lower() in ("false", "0", "no") and r["hasExceptions"]:
                continue

        filtered_records.append(r)

    # Aggregate company-wide KPI totals across all employees for the month
    total_emps = sum(1 for r in records if r["workerType"] == "Regular Employee")
    total_interns = sum(1 for r in records if r["workerType"] == "Intern")
    payroll_recs = len(records)
    total_gross = round(sum(r["monthlyCompensation"] for r in records), 2)
    total_lop = round(sum(r["lopDeduction"] for r in records), 2)
    gross_earned = round(sum(r["grossEarnedSalary"] for r in records), 2)
    total_pt = round(sum(r["ptDeducted"] for r in records), 2)
    total_other_ded = round(sum(r["otherDeductions"] for r in records), 2)
    total_ded = round(total_pt + total_other_ded, 2)
    total_net = round(sum(r["netSalary"] for r in records), 2)
    exception_cnt = sum(1 for r in records if r["hasExceptions"])

    # Persist updated aggregate totals onto the master payroll_runs record
    db.execute(text("""
        UPDATE payroll_runs
        SET total_employees = :te,
            total_interns = :ti,
            total_gross = :tg,
            total_lop = :tl,
            total_pt = :tpt,
            total_other_deductions = :tod,
            total_net = :tn,
            total_exceptions = :texc,
            updated_at = CURRENT_TIMESTAMP
        WHERE month = :m AND year = :y
    """), {
        "te": total_emps,
        "ti": total_interns,
        "tg": gross_earned,
        "tl": total_lop,
        "tpt": total_pt,
        "tod": total_other_ded,
        "tn": total_net,
        "texc": exception_cnt,
        "m": sel_month,
        "y": sel_year
    })
    db.commit()

    # Reload payroll_runs row to return the latest timestamps and totals
    run_updated = db.execute(
        text("SELECT * FROM payroll_runs WHERE month = :m AND year = :y"),
        {"m": sel_month, "y": sel_year}
    ).mappings().first()

    # Return filtered records (under legacy/current keys), KPI summary, run info, and settings
    return {
        "records": filtered_records,
        "items": filtered_records,
        "data": filtered_records,
        "summary": {
            "totalEmployees": total_emps,
            "totalInterns": total_interns,
            "payrollRecords": payroll_recs,
            "grossPayroll": gross_earned,
            "grossConfigured": total_gross,
            "totalLop": total_lop,
            "totalPt": total_pt,
            "totalOtherDeductions": total_other_ded,
            "totalDeductions": total_ded,
            "netPayroll": total_net,
            "payrollExceptions": exception_cnt,
            "calendarDays": cal_days,
            "month": sel_month,
            "year": sel_year,
            "status": run_updated.get("status") if run_updated else "Draft",
            # Verify earned gross minus deductions reconciles with net payroll within 5 paise
            "isReconciled": abs((gross_earned - total_ded) - total_net) < 0.05
        },
        "run": dict(run_updated) if run_updated else {
            "month": sel_month, "year": sel_year, "status": "Draft", "calendar_days": cal_days
        },
        "settings": settings
    }


# ==============================================================================
# PAYROLL FINALIZATION & PAYSLIP SYNCHRONIZATION
# ==============================================================================
# Purpose: Lock a monthly payroll run and synchronize finalized payslips into
#          the payslips table so employees can view and download them.
# Inputs: db (Session), month (str), year (int), user_name (str),
#         allow_with_exceptions (bool override flag).
# Outputs: Dict with status, confirmation message, month, and year.
# ==============================================================================
def finalize_monthly_payroll(
    db: Session,
    month: str,
    year: int,
    user_name: str = "Admin",
    allow_with_exceptions: bool = False
) -> dict:
    """
    Finalizes the monthly payroll:
    - Validates no blocking exceptions exist (unless authorized override)
    - Sets payroll run status to 'Finalized'
    - Synchronizes finalized payslips into `payslips` table so Employee Portal reflects them immediately.
    """
    # Ensure required tables exist
    init_payslips_table(db)
    
    # Fetch or compute the current payroll records and summary for the month
    payroll_data = get_all_payroll_records(db, month=month, year=str(year), force_recalculate=False)
    summary = payroll_data["summary"]
    records = payroll_data["records"]
    settings = payroll_data["settings"]

    # Abort finalization when unresolved exceptions exist unless admin override is enabled
    if summary["payrollExceptions"] > 0 and not allow_with_exceptions:
        raise ValueError(
            f"Cannot finalize payroll: {summary['payrollExceptions']} unresolved exceptions exist. "
            "Resolve exceptions or provide admin override."
        )

    # Lock the master payroll_runs entry and record who finalized it
    db.execute(text("""
        UPDATE payroll_runs
        SET status = 'Finalized',
            finalized_at = CURRENT_TIMESTAMP,
            finalized_by = :u,
            updated_at = CURRENT_TIMESTAMP
        WHERE month = :m AND year = :y
    """), {"u": user_name, "m": month, "y": year})

    # Mark all individual payroll_records rows for this month as Finalized
    db.execute(text("""
        UPDATE payroll_records
        SET status = 'Finalized',
            updated_at = CURRENT_TIMESTAMP
        WHERE month = :m AND year = :y
    """), {"m": month, "y": year})

    # Derive Indian financial year (April-March) for payslip grouping
    m_idx = get_month_index(month)
    fin_year = f"{year}-{year + 1}" if m_idx >= 4 else f"{year - 1}-{year}"
    cal_days = summary["calendarDays"]

    # Build batch payslip rows from calculated records for employees with positive earnings
    payslip_rows_to_save = []
    for r in records:
        emp_code = r["employeeId"]
        net_sal = float(r["netSalary"] or 0.0)
        gross_earn = float(r["grossEarnedSalary"] or 0.0)
        
        # Skip employees without positive gross earnings
        if gross_earn <= 0:
            continue

        # Reuse exact earned components and deductions from the payroll calculation
        basic = float(r.get("earnBasic") or 0.0)
        hra = float(r.get("earnHra") or 0.0)
        special = float(r.get("earnOtherAllo") or 0.0)
        pt_val = float(r["ptDeducted"] or 0.0)
        other_val = float(r["otherDeductions"] or 0.0)
        pf = float(r.get("pfDeduction") or 0.0)
        esic_val = float(r.get("esicDeduction") or 0.0)
        tds_val = float(r.get("tdsDeduction") or 0.0)
        lwf_val = float(r.get("lwfDeduction") or 0.0)
        total_ded = round(pt_val + other_val + pf + esic_val + tds_val + lwf_val, 2)
        empr_pct = float(settings.get("pf_employer_percent", 12.00) or 12.00)
        pf_wages_val = float(r.get("pfWages") or 0.0)
        employer_pf = round(pf_wages_val * empr_pct / 100.0, 2) if pf > 0 else 0.0
        ctc_val = round(gross_earn + employer_pf, 2)

        payslip_rows_to_save.append({
            "emp_code": emp_code,
            "employee_name": r["employeeName"],
            "month": month,
            "year": year,
            "fin_year": fin_year,
            "basic_salary": basic,
            "hra": hra,
            "special_allowance": special,
            "gross_earnings": gross_earn,
            "pf_deduction": pf,
            "pt_deduction": pt_val,
            "total_deductions": total_ded,
            "net_salary": net_sal,
            "employer_pf": employer_pf,
            "employer_contributions": employer_pf,
            "ctc": ctc_val,
            "total_days": cal_days,
            "paid_days": int(round(r["paidEquivalentDays"])),
        })

    # Batch UPSERT finalized payslips so no duplicate (emp_code, month, year) rows exist
    if payslip_rows_to_save:
        db.execute(text("""
            INSERT INTO payslips (
                emp_code, employee_name, month, year, financial_year,
                basic_salary, hra, special_allowance, gross_earnings,
                pf_deduction, pt_deduction, total_deductions, net_salary,
                employer_pf, employer_contributions, ctc,
                total_days, paid_days, status, generated_on
            ) VALUES (
                :emp_code, :employee_name, :month, :year, :fin_year,
                :basic_salary, :hra, :special_allowance, :gross_earnings,
                :pf_deduction, :pt_deduction, :total_deductions, :net_salary,
                :employer_pf, :employer_contributions, :ctc,
                :total_days, :paid_days, 'Finalized', CURRENT_DATE
            )
            ON CONFLICT (emp_code, month, year) DO UPDATE SET
                employee_name = EXCLUDED.employee_name,
                basic_salary = EXCLUDED.basic_salary,
                hra = EXCLUDED.hra,
                special_allowance = EXCLUDED.special_allowance,
                gross_earnings = EXCLUDED.gross_earnings,
                pf_deduction = EXCLUDED.pf_deduction,
                pt_deduction = EXCLUDED.pt_deduction,
                total_deductions = EXCLUDED.total_deductions,
                net_salary = EXCLUDED.net_salary,
                employer_pf = EXCLUDED.employer_pf,
                employer_contributions = EXCLUDED.employer_contributions,
                ctc = EXCLUDED.ctc,
                total_days = EXCLUDED.total_days,
                paid_days = EXCLUDED.paid_days,
                status = 'Finalized',
                generated_on = CURRENT_DATE;
        """), payslip_rows_to_save)

    db.commit()
    return {
        "status": "success",
        "message": f"Payroll for {month} {year} has been finalized and synchronized with Employee Payslips.",
        "month": month,
        "year": year
    }


# Purpose: Unlock a finalized payroll run back to Draft so records can be recalculated.
# Inputs: db (Session), month (str), year (int), user_name (str).
# Outputs: Dict with status, message, month, and year.
def reopen_monthly_payroll(db: Session, month: str, year: int, user_name: str = "Admin") -> dict:
    """Reopens a finalized payroll back to Draft status for review and recalculation."""
    # Revert the month's payroll_runs row to Draft and audit who reopened it
    db.execute(text("""
        UPDATE payroll_runs
        SET status = 'Draft',
            reopened_at = CURRENT_TIMESTAMP,
            reopened_by = :u,
            updated_at = CURRENT_TIMESTAMP
        WHERE month = :m AND year = :y
    """), {"u": user_name, "m": month, "y": year})

    # Revert employee payroll_records rows for this month to Calculated
    db.execute(text("""
        UPDATE payroll_records
        SET status = 'Calculated',
            updated_at = CURRENT_TIMESTAMP
        WHERE month = :m AND year = :y
    """), {"m": month, "y": year})

    db.commit()
    return {
        "status": "success",
        "message": f"Payroll for {month} {year} has been reopened to Draft.",
        "month": month,
        "year": year
    }


# Purpose: Record HR's intern conversion decision and update profile/salary/notifications when converted.
# Inputs: db (Session), emp_code (str), payload (dict with decision, dates, notes, new_salary),
#         user_name (str).
# Outputs: Dict with status, message, decision, and effective_date.
def record_intern_conversion(
    db: Session,
    emp_code: str,
    payload: dict,
    user_name: str = "Admin"
) -> dict:
    """
    HR / Admin records intern conversion decision:
    - Converted: updates profile_master to Employee and sets effective date
    - Extended: extends internship period by X months
    - Not Converted: maintains intern status
    - Sends official notification to employee
    """
    # Extract decision details from request payload
    decision = payload.get("decision", "Converted")  # Converted, Extended, Not Converted
    eff_date_raw = payload.get("effective_employee_date")
    ext_months = int(payload.get("extension_months") or 0)
    notes = str(payload.get("notes") or "")
    new_salary = payload.get("new_salary")

    # Parse effective conversion date, falling back to today when invalid or omitted for Converted
    eff_date = None
    if eff_date_raw:
        try:
            eff_date = date.fromisoformat(str(eff_date_raw)[:10])
        except Exception:
            eff_date = date.today()
    elif decision == "Converted":
        eff_date = date.today()

    # Persist the decision audit row in intern_conversion_records
    db.execute(text("""
        INSERT INTO intern_conversion_records (
            emp_code, decision, effective_employee_date, extension_months,
            notes, decided_by, decided_at, created_at, updated_at
        ) VALUES (
            :c, :dec, :eff, :ext,
            :n, :by, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        )
    """), {
        "c": emp_code,
        "dec": decision,
        "eff": eff_date,
        "ext": ext_months,
        "n": notes,
        "by": user_name
    })

    # Promote employee profile, update salary if provided, and send in-app notification
    if decision == "Converted":
        db.execute(text("""
            UPDATE profile_master
            SET employment_type = 'Full-time',
                employment_status = 'Active'
            WHERE emp_code = :c
        """), {"c": emp_code})

        if new_salary and float(new_salary) > 0:
            gross_val = float(new_salary)
            calc = calculate_salary_breakdown(gross_val)
            db.execute(text("""
                UPDATE payroll_profiles
                SET gross_salary = :gross_salary,
                    basic_salary = :basic_salary,
                    hra = :hra,
                    special_allowance = :special_allowance,
                    net_salary = :net_salary,
                    status = 'Configured',
                    effective_date = :eff,
                    updated_at = CURRENT_TIMESTAMP
                WHERE emp_code = :c
            """), {"c": emp_code, "eff": eff_date, **calc})

        # Best-effort in-app notification (ignore if notifications table is unavailable)
        try:
            db.execute(text("""
                INSERT INTO notifications (
                    emp_code, title, message, type, is_read, created_at
                ) VALUES (
                    :c, 'Employment Status Updated',
                    'Your employment status has been updated from Intern to Employee. Your applicable leave policy is now Employee Leave Policy.',
                    'HR_UPDATE', FALSE, CURRENT_TIMESTAMP
                )
            """), {"c": emp_code})
        except Exception:
            pass

    db.commit()
    return {
        "status": "success",
        "message": f"Intern conversion recorded for {emp_code}: {decision}",
        "decision": decision,
        "effective_date": str(eff_date or "")
    }


# Purpose: Fetch all historical payroll_runs summaries sorted newest first.
# Inputs: db (Session).
# Outputs: List of dicts representing payroll_runs rows.
def get_payroll_history(db: Session) -> list:
    """Returns all historical payroll runs with summaries."""
    # Sort by year descending and calendar month descending (December=12 .. January=1)
    rows = db.execute(text("""
        SELECT * FROM payroll_runs
        ORDER BY year DESC,
            CASE month
                WHEN 'December' THEN 12 WHEN 'November' THEN 11 WHEN 'October' THEN 10
                WHEN 'September' THEN 9 WHEN 'August' THEN 8 WHEN 'July' THEN 7
                WHEN 'June' THEN 6 WHEN 'May' THEN 5 WHEN 'April' THEN 4
                WHEN 'March' THEN 3 WHEN 'February' THEN 2 WHEN 'January' THEN 1
                ELSE 0
            END DESC
    """)).mappings().all()

    return [dict(r) for r in rows]



# Purpose: Generate and persist a single employee's payslip for a given month and year.
# Inputs: db (Session), emp_code (str), month (str), year (int).
# Outputs: Dict of the saved payslips row (or calculated fallback dict).
def generate_payslip_for_employee_record(
    db: Session,
    emp_code: str,
    month: str,
    year: int
) -> dict:
    """
    Generates and persists an actual payslip in the database.
    Throws error if salary is not configured.
    Prorates according to joining date if mid-month joining.
    Prevents duplicates using (emp_code, month, year) unique key.
    """
    init_payslips_table(db)

    # Fetch employee profile and verify existence
    emp = db.execute(
        text("SELECT * FROM profile_master WHERE emp_code = :c"),
        {"c": emp_code}
    ).mappings().first()

    if not emp:
        raise ValueError(f"Employee {emp_code} not found.")

    # Fetch payroll profile and require a positive gross salary
    prof = db.execute(
        text("SELECT * FROM payroll_profiles WHERE emp_code = :c"),
        {"c": emp_code}
    ).mappings().first()

    gross_salary = float(prof.get("gross_salary") or 0.0) if prof else 0.0
    if gross_salary <= 0:
        raise ValueError(f"Cannot generate payslip: Payroll setup required for {emp_code}.")

    # Resolve month bounds and employee joining date for tenure proration
    total_days = get_days_in_month(month, year)
    m_idx = get_month_index(month)
    period_start = date(year, m_idx, 1)
    period_end = date(year, m_idx, total_days)

    raw_join = emp.get("emp_join_date")
    join_d = None
    if raw_join:
        if isinstance(raw_join, date):
            join_d = raw_join
        elif isinstance(raw_join, str):
            try:
                join_d = date.fromisoformat(raw_join[:10])
            except Exception:
                pass

    # Reject payslip generation for periods before the employee joined
    if join_d and join_d > period_end:
        raise ValueError(f"Cannot generate payslip: Employee joined on {join_d}, after this pay period ({month} {year}).")

    # Prorate gross salary if the employee joined mid-month
    if join_d and join_d >= period_start and join_d <= period_end:
        paid_days = total_days - join_d.day + 1
        ratio = paid_days / total_days
        actual_gross = round(gross_salary * ratio, 2)
    else:
        paid_days = total_days
        actual_gross = gross_salary

    calc = calculate_salary_breakdown(actual_gross)

    # Build display name and Indian financial year label
    first_n = emp.get("first_name") or ""
    last_n = emp.get("last_name") or ""
    full_name = f"{first_n} {last_n}".strip() or emp_code
    fin_year = f"{year}-{year + 1}" if m_idx >= 4 else f"{year - 1}-{year}"

    # UPSERT into payslips using the (emp_code, month, year) unique constraint
    db.execute(text("""
        INSERT INTO payslips (
            emp_code, employee_name, month, year, financial_year,
            basic_salary, hra, special_allowance, gross_earnings,
            pf_deduction, pt_deduction, total_deductions, net_salary,
            employer_pf, employer_contributions, ctc,
            total_days, paid_days, status, generated_on
        ) VALUES (
            :emp_code, :employee_name, :month, :year, :fin_year,
            :basic_salary, :hra, :special_allowance, :gross_earnings,
            :pf_deduction, :pt_deduction, :total_deductions, :net_salary,
            :employer_pf, :employer_contributions, :ctc,
            :total_days, :paid_days, 'Generated', CURRENT_DATE
        )
        ON CONFLICT (emp_code, month, year) DO UPDATE SET
            employee_name = EXCLUDED.employee_name,
            basic_salary = EXCLUDED.basic_salary,
            hra = EXCLUDED.hra,
            special_allowance = EXCLUDED.special_allowance,
            gross_earnings = EXCLUDED.gross_earnings,
            pf_deduction = EXCLUDED.pf_deduction,
            pt_deduction = EXCLUDED.pt_deduction,
            total_deductions = EXCLUDED.total_deductions,
            net_salary = EXCLUDED.net_salary,
            employer_pf = EXCLUDED.employer_pf,
            employer_contributions = EXCLUDED.employer_contributions,
            ctc = EXCLUDED.ctc,
            total_days = EXCLUDED.total_days,
            paid_days = EXCLUDED.paid_days,
            status = 'Generated',
            generated_on = CURRENT_DATE;
    """), {
        "emp_code": emp_code,
        "employee_name": full_name,
        "month": month,
        "year": year,
        "fin_year": fin_year,
        "total_days": total_days,
        "paid_days": paid_days,
        **calc
    })
    db.commit()

    # Reload and return the persisted payslip row
    saved = db.execute(
        text("SELECT * FROM payslips WHERE emp_code = :c AND month = :m AND year = :y"),
        {"c": emp_code, "m": month, "y": year}
    ).mappings().first()

    return dict(saved) if saved else {"emp_code": emp_code, "month": month, "year": year, **calc}


# Purpose: Mark a payslip (by numeric ID or composite 'rec-CODE-Month-Year' ID) as Approved.
# Inputs: db (Session), record_id (str), month (str), year (int|None).
# Outputs: Dict containing approval status and optional payslip/employee IDs.
def approve_payroll_record(db: Session, record_id: str, month: str = "", year: int = None) -> dict:
    """Marks payslip or payroll record as Approved."""
    init_payslips_table(db)

    # Approve directly when given a numeric payslip primary key
    if str(record_id).isdigit():
        db.execute(
            text("UPDATE payslips SET status = 'Approved' WHERE id = :id"),
            {"id": int(record_id)}
        )
        db.commit()
        return {"id": record_id, "status": "Approved"}

    # Parse composite record IDs formatted as rec-<emp_code>-<month>-<year>
    parts = str(record_id).split("-")
    if len(parts) >= 4:
        emp_c = parts[1]
        m = parts[2]
        y = int(parts[3])
        ps = generate_payslip_for_employee_record(db, emp_c, m, y)
        db.execute(
            text("UPDATE payslips SET status = 'Approved' WHERE emp_code = :c AND month = :m AND year = :y"),
            {"c": emp_c, "m": m, "y": y}
        )
        db.commit()
        return {"id": ps.get("id"), "emp_code": emp_c, "status": "Approved"}

    return {"status": "Approved"}


# Purpose: Update an employee's salary components, PF/TDS/arrears, and save to payroll_profiles.
# Inputs: db (Session), emp_code (str), payload (dict of salary components and deductions).
# Outputs: Dict with emp_code, status, updated salary breakdown, and any wage_rule_warning.
def update_employee_salary_configuration(
    db: Session,
    emp_code: str,
    payload: dict
) -> dict:
    """Admin updates salary components for an employee."""
    init_payslips_table(db)

    # Resolve monthly gross salary from direct gross field or 2x basic salary
    gross_val = None
    if "gross_salary" in payload or "grossSalary" in payload or "gross" in payload:
        gross_val = float(payload.get("gross_salary") or payload.get("grossSalary") or payload.get("gross") or 0.0)
    elif "basic_salary" in payload or "basicSalary" in payload:
        b = float(payload.get("basic_salary") or payload.get("basicSalary") or 0.0)
        gross_val = b * 2.0  # Basic pay is 50% of gross by default

    if gross_val is None or gross_val <= 0:
        raise ValueError("Valid gross salary is required.")

    # Calculate baseline breakdown respecting company and employee PF flags
    settings = get_payroll_settings(db)
    co_pf = bool(settings.get("pf_applicable", False))
    emp_pf = bool(payload.get("pf_applicable", False)) if "pf_applicable" in payload else False
    calc = calculate_salary_breakdown(gross_val, pf_applicable=(co_pf and emp_pf), pf_wage_ceiling=float(settings.get("pf_wage_ceiling", 25000.00)))
    calc["pf_applicable"] = emp_pf

    # Apply explicit HR component overrides if provided
    if "basic_salary" in payload and float(payload.get("basic_salary") or 0) > 0:
        calc["basic_salary"] = float(payload.get("basic_salary"))
    if "hra" in payload and float(payload.get("hra") or 0) > 0:
        calc["hra"] = float(payload.get("hra"))
    if "special_allowance" in payload and float(payload.get("special_allowance") or 0) > 0:
        calc["special_allowance"] = float(payload.get("special_allowance"))
    elif "flexi_allowance" in payload and float(payload.get("flexi_allowance") or 0) > 0:
        calc["special_allowance"] = float(payload.get("flexi_allowance"))
    if "other_deductions" in payload:
        calc["other_deductions"] = float(payload.get("other_deductions") or 0.0)
    
    tds_val = float(payload.get("tds") or payload.get("tds_deduction") or 0.0)
    arrears_val = float(payload.get("arrears") or 0.0)
    calc["tds"] = tds_val
    calc["arrears"] = arrears_val

    # Recompute PF wages from final components using the 50% allowance-cap wage rule
    allowance_excess = max(0.0, round((calc["hra"] + calc["special_allowance"]) - (gross_val * 0.50), 2))
    statutory_wages = round(calc["basic_salary"] + allowance_excess, 2)
    pf_limit = float(settings.get("pf_wage_ceiling", 25000.00))
    pf_wages_final = round(min(statutory_wages, pf_limit) if pf_limit > 0 else statutory_wages, 2)

    if co_pf and emp_pf:
        pf_pct = float(settings.get("pf_employee_percent", 12.00))
        empr_pct = float(settings.get("pf_employer_percent", 12.00))
        calc["pf_wages"] = pf_wages_final
        calc["pf_deduction"] = round(pf_wages_final * pf_pct / 100.0, 2)
        calc["employer_pf"] = round(pf_wages_final * empr_pct / 100.0, 2)
        calc["employer_contributions"] = calc["employer_pf"]
    else:
        calc["pf_wages"] = 0.0
        calc["pf_deduction"] = 0.0
        calc["employer_pf"] = 0.0
        calc["employer_contributions"] = 0.0

    # Recompute total deductions, net salary, and CTC
    calc["total_deductions"] = round(calc["pt_deduction"] + calc["pf_deduction"] + calc["other_deductions"] + calc["tds"], 2)
    calc["net_salary"] = round(gross_val - calc["total_deductions"] + calc["arrears"], 2)
    calc["ctc"] = round(gross_val + calc["employer_contributions"], 2)

    # Attach non-blocking warning if basic pay is below 50% of gross
    calc["statutory_pf_wages"] = statutory_wages
    calc["wage_rule_warning"] = (
        f"Basic pay is below 50% of salary. Allowance money above half ({allowance_excess:.2f}) is counted as wages for PF."
        if allowance_excess > 0 else ""
    )

    # UPSERT updated salary profile into payroll_profiles
    db.execute(text("""
        INSERT INTO payroll_profiles (
            emp_code, basic_salary, hra, special_allowance, gross_salary,
            pf_applicable, pf_deduction, pt_deduction, other_deductions, net_salary,
            employer_pf, employer_contributions, ctc,
            tds, arrears, pay_frequency, status, updated_at
        ) VALUES (
            :c, :basic_salary, :hra, :special_allowance, :gross_salary,
            :pf_applicable, :pf_deduction, :pt_deduction, :other_deductions, :net_salary,
            :employer_pf, :employer_contributions, :ctc,
            :tds, :arrears, 'Monthly', 'Configured', CURRENT_TIMESTAMP
        )
        ON CONFLICT (emp_code) DO UPDATE SET
            basic_salary = EXCLUDED.basic_salary,
            hra = EXCLUDED.hra,
            special_allowance = EXCLUDED.special_allowance,
            gross_salary = EXCLUDED.gross_salary,
            pf_applicable = EXCLUDED.pf_applicable,
            pf_deduction = EXCLUDED.pf_deduction,
            pt_deduction = EXCLUDED.pt_deduction,
            other_deductions = EXCLUDED.other_deductions,
            net_salary = EXCLUDED.net_salary,
            employer_pf = EXCLUDED.employer_pf,
            employer_contributions = EXCLUDED.employer_contributions,
            ctc = EXCLUDED.ctc,
            tds = EXCLUDED.tds,
            arrears = EXCLUDED.arrears,
            status = 'Configured',
            updated_at = CURRENT_TIMESTAMP;
    """), {"c": emp_code, **calc})
    db.commit()

    return {"emp_code": emp_code, "status": "Configured", **calc}


# Purpose: Convert a numeric rupee amount into formal Indian English words (Lakh/Crore).
# Inputs: num (float).
# Outputs: Formatted string ending in 'Rupees Only'.
def _convert_number_to_indian_words(num: float) -> str:
    """Converts a monetary figure to formal Indian currency words."""
    units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
             "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
    n = int(round(num))
    if n == 0:
        return "Zero Rupees Only"

    # Purpose: Recursively convert a non-negative integer into Indian number words.
    # Inputs: val (int).
    # Outputs: Word representation string.
    def convert(val):
        if val < 20:
            return units[val]
        elif val < 100:
            return tens[val // 10] + (" " + units[val % 10] if val % 10 != 0 else "")
        elif val < 1000:
            return units[val // 100] + " Hundred" + (" and " + convert(val % 100) if val % 100 != 0 else "")
        elif val < 100000:
            return convert(val // 1000) + " Thousand" + (" " + convert(val % 1000) if val % 1000 != 0 else "")
        elif val < 10000000:
            return convert(val // 100000) + " Lakh" + (" " + convert(val % 100000) if val % 100000 != 0 else "")
        else:
            return convert(val // 10000000) + " Crore" + (" " + convert(val % 10000000) if val % 10000000 != 0 else "")

    return convert(n) + " Rupees Only"


# Purpose: Format a numeric amount as Indian Rupee currency with 2-2-3 digit grouping.
# Inputs: val (numeric or numeric-like value).
# Outputs: Formatted string such as '₹1,23,456.00' (or '-₹...').
def _format_inr_currency(val) -> str:
    """Formats numeric monetary values according to the Indian numbering system with Rupee symbol."""
    try:
        f_val = float(val or 0.0)
    except Exception:
        f_val = 0.0
    is_neg = f_val < 0
    f_val = abs(f_val)
    parts = f"{f_val:.2f}".split(".")
    int_part = parts[0]
    dec_part = parts[1]
    
    # Group last 3 digits first, then pairs of 2 digits for Indian numbering commas
    if len(int_part) <= 3:
        formatted = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted = ",".join(groups) + "," + last3
    
    sign = "-" if is_neg else ""
    return f"{sign}₹{formatted}.{dec_part}"


# ==============================================================================
# PYMUPDF OFFICIAL PAYSLIP PDF GENERATOR (A4 PRINT READY)
# ==============================================================================
# Purpose: Render an A4 corporate payslip PDF using PyMuPDF (fitz) from real
#          payroll_records and profile_master data, persisting a Generated
#          payslips row if needed.
# Inputs: db (Session), payslip_id_or_code (str: numeric ID, 'rec-CODE-Month-Year',
#         or emp_code), month (str), year (str).
# Outputs: Raw PDF file bytes.
# ==============================================================================
def generate_payslip_pdf(db: Session, payslip_id_or_code: str, month: str = "", year: str = "") -> bytes:
    """
    Generates official corporate PDF payslip bytes using PyMuPDF (fitz) from real database data.
    Flow per requirements:
      1. Identify Employee Code, Month, and Year from input (composite id, record id, or emp_code).
      2. Verify Employee exists in profile_master.
      3. Resolve payroll record in payroll_records for the selected month/year.
         If payroll record doesn't exist yet, computes it dynamically and persists it.
      4. Check if payslip already exists in payslips table; if missing, generate and persist it.
      5. Render comprehensive, auditable PDF matching all required earnings, deductions, and attendance fields.
    """
    # Ensure payroll tables exist
    init_payslips_table(db)

    # Normalize input identifier, month, and year
    raw_id = str(payslip_id_or_code or "").strip()
    target_code = raw_id
    target_month = str(month or "").strip()
    target_year = int(year) if str(year or "").strip().isdigit() else None

    # Parse composite IDs formatted as rec-<emp_code>-<month>-<year>
    if raw_id.startswith("rec-"):
        parts = raw_id.split("-")
        if len(parts) >= 2:
            target_code = parts[1]
        if len(parts) >= 3 and not target_month:
            target_month = parts[2]
        if len(parts) >= 4 and not target_year:
            target_year = int(parts[3]) if parts[3].isdigit() else None

    # Resolve numeric IDs against payroll_records first, then payslips
    pr_row = None
    if raw_id.isdigit():
        num_id = int(raw_id)
        pr_match = db.execute(
            text("SELECT * FROM payroll_records WHERE id = :id"),
            {"id": num_id}
        ).mappings().first()
        if pr_match:
            pr_row = pr_match
            target_code = pr_row["emp_code"]
            if not target_month:
                target_month = pr_row["month"]
            if not target_year:
                target_year = int(pr_row["year"])
        else:
            ps_match = db.execute(
                text("SELECT * FROM payslips WHERE id = :id"),
                {"id": num_id}
            ).mappings().first()
            if ps_match:
                target_code = ps_match["emp_code"]
                if not target_month:
                    target_month = ps_match["month"]
                if not target_year:
                    target_year = int(ps_match["year"])

    # Fall back to default month/year when unspecified or invalid
    now = datetime.now()
    if not target_month or target_month not in MONTH_NAMES:
        target_month = "October" if now.year == 2026 else MONTH_NAMES[now.month - 1]
    if not target_year:
        target_year = 2026 if now.year == 2026 else now.year

    # Verify employee exists in profile_master (case-insensitive emp_code match)
    emp = db.execute(
        text("SELECT * FROM profile_master WHERE emp_code = :c OR LOWER(emp_code) = LOWER(:c)"),
        {"c": target_code}
    ).mappings().first()

    if not emp:
        raise ValueError(f"Employee '{target_code}' not found in database.")

    emp_code = emp["emp_code"]

    # Look up the employee's payroll_records row for the target month and year
    if not pr_row:
        pr_row = db.execute(
            text("""
                SELECT * FROM payroll_records 
                WHERE (emp_code = :c OR LOWER(emp_code) = LOWER(:c))
                  AND month = :m
                  AND year = :y
            """),
            {"c": emp_code, "m": target_month, "y": target_year}
        ).mappings().first()

    # Auto-calculate payroll for the month if no payroll_records row exists yet
    if not pr_row:
        try:
            get_all_payroll_records(db, search=emp_code, month=target_month, year=str(target_year))
            pr_row = db.execute(
                text("""
                    SELECT * FROM payroll_records 
                    WHERE (emp_code = :c OR LOWER(emp_code) = LOWER(:c))
                      AND month = :m
                      AND year = :y
                """),
                {"c": emp_code, "m": target_month, "y": target_year}
            ).mappings().first()
        except Exception as e:
            logger.warning(f"Could not auto-calculate payroll record for {emp_code}: {e}")

    if not pr_row:
        raise ValueError(f"Payroll record for employee '{emp_code}' not found for {target_month} {target_year}. Salary setup may be required.")

    # Extract earnings, deductions, day counts, and Indian financial year for the PDF
    first_n = emp.get("first_name") or ""
    last_n = emp.get("last_name") or ""
    full_name = pr_row.get("employee_name") or f"{first_n} {last_n}".strip() or emp_code
    m_idx = get_month_index(target_month)
    fin_year = f"{target_year}-{target_year + 1}" if m_idx >= 4 else f"{target_year - 1}-{target_year}"
    cal_days = int(pr_row.get("calendar_days") or get_days_in_month(target_month, target_year))
    paid_days = int(float(pr_row.get("paid_equivalent_days") or cal_days))

    basic_val = float(pr_row.get("earn_basic") or pr_row.get("basic_salary") or 0.0)
    hra_val = float(pr_row.get("earn_hra") or pr_row.get("hra") or 0.0)
    special_val = float(pr_row.get("earn_special_allowance") or pr_row.get("special_allowance") or 0.0)
    gross_val = float(pr_row.get("gross_earned_salary") or 0.0)
    pf_val = float(pr_row.get("pf_deduction") or 0.0)
    pt_val = float(pr_row.get("pt_deduction") or 0.0)
    esic_val = float(pr_row.get("esic_deduction") or 0.0)
    tds_val = float(pr_row.get("tds_deduction") or 0.0)
    lwf_val = float(pr_row.get("lwf_deduction") or 0.0)
    lop_ded_val = float(pr_row.get("lop_deduction") or 0.0)
    other_ded_val = float(pr_row.get("other_deductions") or 0.0)
    arrears_val = float(pr_row.get("arrears") or 0.0)
    net_val = float(pr_row.get("net_salary") or 0.0)
    total_ded = round(pf_val + pt_val + esic_val + tds_val + lwf_val + other_ded_val, 2)
    monthly_comp = float(pr_row.get("monthly_compensation") or gross_val)

    # UPSERT payslip record into payslips table to keep persisted state in sync
    db.execute(text("""
        INSERT INTO payslips (
            emp_code, employee_name, month, year, financial_year,
            basic_salary, hra, special_allowance, gross_earnings,
            pf_deduction, pt_deduction, total_deductions, net_salary,
            employer_pf, employer_contributions, ctc,
            total_days, paid_days, status, generated_on
        ) VALUES (
            :emp_code, :employee_name, :month, :year, :fin_year,
            :basic, :hra, :special, :gross,
            :pf, :pt, :tot_ded, :net,
            0.0, 0.0, :ctc,
            :tot_days, :paid_days, 'Generated', CURRENT_DATE
        )
        ON CONFLICT (emp_code, month, year) DO UPDATE SET
            employee_name = EXCLUDED.employee_name,
            basic_salary = EXCLUDED.basic_salary,
            hra = EXCLUDED.hra,
            special_allowance = EXCLUDED.special_allowance,
            gross_earnings = EXCLUDED.gross_earnings,
            pf_deduction = EXCLUDED.pf_deduction,
            pt_deduction = EXCLUDED.pt_deduction,
            total_deductions = EXCLUDED.total_deductions,
            net_salary = EXCLUDED.net_salary,
            ctc = EXCLUDED.ctc,
            total_days = EXCLUDED.total_days,
            paid_days = EXCLUDED.paid_days,
            status = 'Generated',
            generated_on = CURRENT_DATE;
    """), {
        "emp_code": emp_code,
        "employee_name": full_name,
        "month": target_month,
        "year": target_year,
        "fin_year": fin_year,
        "basic": basic_val,
        "hra": hra_val,
        "special": special_val,
        "gross": gross_val,
        "pf": pf_val,
        "pt": pt_val,
        "tot_ded": total_ded,
        "net": net_val,
        "ctc": monthly_comp,
        "tot_days": cal_days,
        "paid_days": paid_days
    })
    db.commit()

    # Prepare employee display metadata and attendance metrics for PDF rendering
    dept = pr_row.get("department") or emp.get("department") or "Executive"
    desig = pr_row.get("designation") or emp.get("designation") or "Officer"
    worker_type = pr_row.get("worker_type") or emp.get("employment_type") or "Regular Employee"
    emp_status = pr_row.get("employment_status") or emp.get("employment_status") or "Active"
    raw_join = pr_row.get("joining_date") or emp.get("emp_join_date")
    try:
        join_str = datetime.strptime(str(raw_join)[:10], "%Y-%m-%d").strftime("%d %b %Y") if raw_join else "15 Jan 2024"
    except Exception:
        join_str = str(raw_join)[:10] if raw_join else "15 Jan 2024"

    is_intern = "intern" in str(worker_type).lower()

    pres_days = float(pr_row.get("present_days") or 0.0)
    half_days = float(pr_row.get("half_days") or 0.0)
    p_leave = float(pr_row.get("paid_leave_days") or 0.0)
    up_leave = float(pr_row.get("unpaid_leave_days") or 0.0)
    w_off = float(pr_row.get("weekly_off_days") or 0.0)
    holidays = float(pr_row.get("holiday_days") or 0.0)
    absent = float(pr_row.get("absent_days") or 0.0)
    lop_days = float(pr_row.get("lop_days") or 0.0)
    daily_sal = float(pr_row.get("daily_salary") or (monthly_comp / cal_days if cal_days else 0.0))
    pf_wages = float(pr_row.get("pf_wages") or 0.0)

    # Load cached Poppins font paths and initialize A4 PDF page
    _fpaths = _get_poppins_font_paths()
    font_reg  = _fpaths["reg"]
    font_med  = _fpaths["med"]
    font_semi = _fpaths["semi"]
    font_bold = _fpaths["bold"]

    doc = fitz.open()
    page = doc.new_page(width=595.28, height=841.89)  # Standard A4: 595.28 x 841.89 points

    # Embed Poppins TTF fonts if all four files exist; otherwise fall back to Helvetica
    has_poppins = os.path.exists(font_reg) and os.path.exists(font_med) and os.path.exists(font_semi) and os.path.exists(font_bold)
    if has_poppins:
        page.insert_font(fontname="poppins-reg", fontfile=font_reg)
        page.insert_font(fontname="poppins-med", fontfile=font_med)
        page.insert_font(fontname="poppins-semi", fontfile=font_semi)
        page.insert_font(fontname="poppins-bold", fontfile=font_bold)
        f_obj_reg = fitz.Font(fontfile=font_reg)
        f_obj_med = fitz.Font(fontfile=font_med)
        f_obj_semi = fitz.Font(fontfile=font_semi)
        f_obj_bold = fitz.Font(fontfile=font_bold)
        fn_reg, fn_med, fn_semi, fn_bold = "poppins-reg", "poppins-med", "poppins-semi", "poppins-bold"
    else:
        f_obj_reg = fitz.Font("helv")
        f_obj_med = fitz.Font("helv")
        f_obj_semi = fitz.Font("helv-bold")
        f_obj_bold = fitz.Font("helv-bold")
        fn_reg, fn_med, fn_semi, fn_bold = "helv", "helv", "helv-bold", "helv-bold"

    # Outer page border frame
    page.draw_rect(fitz.Rect(26, 24, 569, 818), color=(0.84, 0.86, 0.90), width=1)

    # 1. Header Banner (company title and month/financial-year pill)
    page.draw_rect(fitz.Rect(26, 24, 569, 92), color=(0.38, 0.22, 0.82), fill=(0.38, 0.22, 0.82))
    page.insert_text((42, 54), "LA ESFERA INFOTECH PRIVATE LIMITED", fontsize=14.5, fontname=fn_bold, color=(1, 1, 1))
    page.insert_text((42, 73), "OFFICIAL MONTHLY SALARY STATEMENT / PAYSLIP", fontsize=9.2, fontname=fn_med, color=(0.88, 0.85, 0.98))

    page.draw_rect(fitz.Rect(415, 38, 555, 78), color=(1, 1, 1), fill=(0.46, 0.31, 0.88), width=0.8)
    month_txt = f"{target_month.upper()} {target_year}"
    page.insert_text((428, 56), month_txt, fontsize=11, fontname=fn_bold, color=(1, 1, 1))
    page.insert_text((428, 71), f"FINANCIAL YEAR {fin_year}", fontsize=7.8, fontname=fn_med, color=(0.92, 0.90, 0.99))

    # Purpose: Draw text onto the PDF page, shrinking font size down to 7pt to fit max_w.
    # Inputs: pt (tuple), text_val (Any), max_w (float), f_obj (fitz.Font), fontname (str),
    #         base_sz (float), color (tuple).
    # Outputs: None (draws directly onto page).
    def insert_fitted(pt, text_val, max_w, f_obj, fontname, base_sz=9.0, color=(0.1, 0.1, 0.1)):
        sz = base_sz
        while sz > 7.0 and f_obj.text_length(str(text_val), fontsize=sz) > max_w:
            sz -= 0.5
        page.insert_text(pt, str(text_val), fontsize=sz, fontname=fontname, color=color)

    # 2. Employee Information Card (name, ID, department, designation, status, join date)
    page.draw_rect(fitz.Rect(36, 102, 559, 200), color=(0.86, 0.88, 0.93), fill=(0.975, 0.982, 0.995), width=0.8)
    page.draw_rect(fitz.Rect(36, 102, 559, 123), color=(0.86, 0.88, 0.93), fill=(0.93, 0.94, 0.98), width=0.8)
    page.insert_text((48, 117), "EMPLOYEE INFORMATION", fontsize=8.2, fontname=fn_bold, color=(0.30, 0.25, 0.65))

    page.insert_text((48, 140), "Employee Name:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    insert_fitted((144, 140), full_name, 160, f_obj_bold, fn_bold, 9.2, (0.08, 0.12, 0.20))
    page.insert_text((315, 140), "Worker Type:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    page.insert_text((408, 140), str(worker_type), fontsize=9, fontname=fn_semi, color=(0.10, 0.14, 0.22))

    page.insert_text((48, 156), "Employee ID:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    page.insert_text((144, 156), str(emp_code), fontsize=9, fontname=fn_bold, color=(0.35, 0.22, 0.78))
    page.insert_text((315, 156), "Status:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    page.insert_text((408, 156), str(emp_status), fontsize=9, fontname=fn_semi, color=(0.08, 0.50, 0.22))

    page.insert_text((48, 172), "Department:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    insert_fitted((144, 172), dept, 160, f_obj_med, fn_med, 8.8, (0.12, 0.16, 0.24))
    page.insert_text((315, 172), "Joining Date:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    page.insert_text((408, 172), str(join_str), fontsize=8.8, fontname=fn_med, color=(0.12, 0.16, 0.24))

    page.insert_text((48, 188), "Designation:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    insert_fitted((144, 188), desig, 160, f_obj_med, fn_med, 8.8, (0.12, 0.16, 0.24))
    page.insert_text((315, 188), "Financial Year:", fontsize=8.5, fontname=fn_reg, color=(0.42, 0.46, 0.54))
    page.insert_text((408, 188), str(fin_year), fontsize=8.8, fontname=fn_med, color=(0.12, 0.16, 0.24))

    # 3. Attendance & Payability Breakdown Grid (2 rows x 5 columns)
    page.draw_rect(fitz.Rect(36, 210, 559, 290), color=(0.84, 0.88, 0.94), fill=(0.965, 0.978, 0.995), width=0.8)
    page.draw_rect(fitz.Rect(36, 210, 559, 230), color=(0.84, 0.88, 0.94), fill=(0.91, 0.94, 0.98), width=0.8)
    page.insert_text((48, 224), f"ATTENDANCE BREAKDOWN — {target_month.upper()} {target_year} ({cal_days} CALENDAR DAYS)", fontsize=8, fontname=fn_bold, color=(0.18, 0.32, 0.60))

    col_xs = [48, 150, 252, 355, 458]
    labels_r1 = ["Present Days", "Half Days", "Paid Leave", "Unpaid Leave", "Weekly Off"]
    vals_r1 = [f"{pres_days:.0f}", f"{half_days:.0f}", f"{p_leave:.0f}", f"{up_leave:.0f}", f"{w_off:.0f}"]
    for x, l, v in zip(col_xs, labels_r1, vals_r1):
        page.insert_text((x, 246), l, fontsize=7.6, fontname=fn_reg, color=(0.45, 0.48, 0.56))
        page.insert_text((x, 259), v, fontsize=9.2, fontname=fn_bold, color=(0.10, 0.14, 0.24))

    labels_r2 = ["Holidays", "Absent Days", "LOP Days", "Paid Days", "Calendar Days"]
    vals_r2 = [f"{holidays:.0f}", f"{absent:.0f}", f"{lop_days:.1f}", f"{paid_days:.1f}", f"{cal_days}"]
    for x, l, v in zip(col_xs, labels_r2, vals_r2):
        page.insert_text((x, 273), l, fontsize=7.6, fontname=fn_reg, color=(0.45, 0.48, 0.56))
        # Highlight LOP days in red when > 0 and Paid Days in green
        c_val = (0.78, 0.15, 0.15) if l == "LOP Days" and lop_days > 0 else (0.08, 0.50, 0.20) if l == "Paid Days" else (0.10, 0.14, 0.24)
        page.insert_text((x, 285), v, fontsize=9.2, fontname=fn_bold, color=c_val)

    # 4. Daily Salary Calculation Formula Strip
    page.draw_rect(fitz.Rect(36, 298, 559, 326), color=(0.85, 0.82, 0.96), fill=(0.96, 0.94, 0.995), width=0.8)
    sal_label = "Monthly Stipend" if is_intern else "Monthly Salary"
    formula_txt = f"DAILY SALARY CALCULATION: {sal_label} ({_format_inr_currency(monthly_comp)}) ÷ Calendar Days ({cal_days}) = {_format_inr_currency(daily_sal)} per day"
    page.insert_text((48, 315), formula_txt, fontsize=8.4, fontname=fn_semi, color=(0.35, 0.22, 0.72))

    # 5. Side-by-Side Earnings & Deductions Tables
    e_left, e_right = 36, 292
    d_left, d_right = 303, 559
    
    page.draw_rect(fitz.Rect(e_left, 334, e_right, 572), color=(0.84, 0.87, 0.94), fill=(1, 1, 1), width=0.8)
    page.draw_rect(fitz.Rect(d_left, 334, d_right, 572), color=(0.94, 0.85, 0.85), fill=(1, 1, 1), width=0.8)

    # Table header bars
    page.draw_rect(fitz.Rect(e_left, 334, e_right, 358), color=(0.84, 0.87, 0.94), fill=(0.92, 0.94, 0.98), width=0.8)
    page.insert_text((48, 350), "EARNINGS", fontsize=8.8, fontname=fn_bold, color=(0.20, 0.28, 0.62))
    hdr_amt = "AMOUNT (INR)"
    page.insert_text((215, 350), hdr_amt, fontsize=8, fontname=fn_bold, color=(0.20, 0.28, 0.62))

    page.draw_rect(fitz.Rect(d_left, 334, d_right, 358), color=(0.94, 0.85, 0.85), fill=(0.98, 0.92, 0.92), width=0.8)
    page.insert_text((315, 350), "DEDUCTIONS", fontsize=8.8, fontname=fn_bold, color=(0.68, 0.15, 0.15))
    page.insert_text((482, 350), hdr_amt, fontsize=8, fontname=fn_bold, color=(0.68, 0.15, 0.15))

    earnings_rows = [
        ("Monthly Stipend" if is_intern else "Monthly Base Salary", monthly_comp),
        ("Earned Basic Salary", basic_val),
        ("Earned HRA", hra_val),
        ("Earned Flexi Allowance", special_val),
        ("Arrears / Additions", arrears_val),
        ("", None),
        ("", None),
        ("", None),
    ]

    deductions_rows = [
        ("PF Wages", pf_wages),
        ("Provident Fund (PF)", pf_val),
        ("Professional Tax (PT)", pt_val),
        ("ESIC", esic_val),
        ("Labour Welfare Fund (LWF)", lwf_val),
        ("TDS", tds_val),
        ("Leave Deduction", lop_ded_val),
        ("Other Deductions", other_ded_val),
    ]

    # Render all 8 aligned rows with alternating zebra shading and right-aligned amounts
    curr_y = 377
    for i in range(8):
        e_label, e_amt = earnings_rows[i]
        d_label, d_amt = deductions_rows[i]

        if i % 2 == 1:
            page.draw_rect(fitz.Rect(e_left + 1, curr_y - 13, e_right - 1, curr_y + 8), color=None, fill=(0.98, 0.985, 1.0))
            page.draw_rect(fitz.Rect(d_left + 1, curr_y - 13, d_right - 1, curr_y + 8), color=None, fill=(1.0, 0.985, 0.985))

        if e_amt is not None and e_label:
            page.insert_text((48, curr_y), e_label, fontsize=8.4, fontname=fn_reg, color=(0.15, 0.18, 0.25))
            amt_str = _format_inr_currency(e_amt)
            tw = f_obj_med.text_length(amt_str, fontsize=8.6)
            page.insert_text((280 - tw, curr_y), amt_str, fontsize=8.6, fontname=fn_med, color=(0.10, 0.14, 0.24))

        if d_label:
            page.insert_text((315, curr_y), d_label, fontsize=8.4, fontname=fn_reg, color=(0.15, 0.18, 0.25))
            amt_str = _format_inr_currency(d_amt)
            tw = f_obj_med.text_length(amt_str, fontsize=8.6)
            page.insert_text((548 - tw, curr_y), amt_str, fontsize=8.6, fontname=fn_med, color=(0.10, 0.14, 0.24))

        curr_y += 21

    # Table footer totals (Gross Earned Salary vs Total Deductions)
    page.draw_rect(fitz.Rect(e_left, 546, e_right, 572), color=(0.84, 0.87, 0.94), fill=(0.92, 0.97, 0.94), width=0.8)
    page.insert_text((48, 562), "GROSS EARNED SALARY", fontsize=8.5, fontname=fn_bold, color=(0.08, 0.45, 0.20))
    gross_str = _format_inr_currency(gross_val)
    gw = f_obj_bold.text_length(gross_str, fontsize=9.2)
    page.insert_text((280 - gw, 562), gross_str, fontsize=9.2, fontname=fn_bold, color=(0.08, 0.45, 0.20))

    page.draw_rect(fitz.Rect(d_left, 546, d_right, 572), color=(0.94, 0.85, 0.85), fill=(0.99, 0.92, 0.92), width=0.8)
    page.insert_text((315, 562), "TOTAL DEDUCTIONS", fontsize=8.5, fontname=fn_bold, color=(0.75, 0.15, 0.15))
    ded_str = _format_inr_currency(total_ded)
    dw = f_obj_bold.text_length(ded_str, fontsize=9.2)
    page.insert_text((548 - dw, 562), ded_str, fontsize=9.2, fontname=fn_bold, color=(0.75, 0.15, 0.15))

    # 6. Net Salary Payable Summary Card (amount, Indian words, reconciliation line)
    page.draw_rect(fitz.Rect(36, 582, 559, 662), color=(0.14, 0.60, 0.30), fill=(0.94, 0.99, 0.95), width=1.4)
    
    page.insert_text((52, 608), "NET SALARY PAYABLE", fontsize=12.5, fontname=fn_bold, color=(0.08, 0.45, 0.20))
    net_str = _format_inr_currency(net_val)
    nw = f_obj_bold.text_length(net_str, fontsize=18)
    page.insert_text((545 - nw, 610), net_str, fontsize=18, fontname=fn_bold, color=(0.08, 0.45, 0.20))

    words_txt = f"Amount in Words: {_convert_number_to_indian_words(net_val)}"
    insert_fitted((52, 630), words_txt, 490, f_obj_semi, fn_semi, 8.5, (0.12, 0.38, 0.20))

    recon_txt = f"Reconciliation: Gross Earned ({_format_inr_currency(gross_val)}) − Total Deductions ({_format_inr_currency(total_ded)}) = Net Salary ({_format_inr_currency(net_val)})"
    page.insert_text((52, 648), recon_txt, fontsize=8.0, fontname=fn_reg, color=(0.35, 0.42, 0.38))

    # 7. Statutory & Policy Notes Box
    page.draw_rect(fitz.Rect(36, 672, 559, 742), color=(0.86, 0.88, 0.92), fill=(0.975, 0.98, 0.99), width=0.8)
    page.insert_text((48, 688), "PAYROLL NOTES", fontsize=8.2, fontname=fn_bold, color=(0.28, 0.32, 0.45))
    if pf_val > 0:
        pf_note = f"• Provident Fund (PF): Calculated on PF wages of {_format_inr_currency(pf_wages)} (PF: {_format_inr_currency(pf_val)})."
    else:
        pf_note = f"• Provident Fund (PF): Currently not applicable under company configuration (PF Wages: {_format_inr_currency(pf_wages)}, PF: {_format_inr_currency(pf_val)})."
    page.insert_text((48, 704), pf_note, fontsize=7.8, fontname=fn_reg, color=(0.38, 0.42, 0.50))
    page.insert_text((48, 718), f"• Professional Tax (PT): Applied according to configured payroll policy ({_format_inr_currency(pt_val)}).", fontsize=7.8, fontname=fn_reg, color=(0.38, 0.42, 0.50))
    page.insert_text((48, 732), f"• Salary is calculated using actual calendar days of the payroll month ({cal_days} Days).", fontsize=7.8, fontname=fn_reg, color=(0.38, 0.42, 0.50))

    # 8. Footer Disclaimer & Authorized Signatory Block
    page.draw_line((36, 752), (559, 752), color=(0.85, 0.87, 0.92), width=0.8)
    
    page.insert_text((38, 770), "This is a system-generated salary statement and does not require a physical signature.", fontsize=7.5, fontname=fn_reg, color=(0.55, 0.58, 0.65))
    now = datetime.now()
    page.insert_text((38, 784), f"Generated on: {now.strftime('%d %b %Y')} · Confidential document for employee use only.", fontsize=7.2, fontname=fn_reg, color=(0.60, 0.64, 0.70))

    page.draw_line((390, 780), (545, 780), color=(0.60, 0.65, 0.75), width=0.8)
    page.insert_text((410, 794), "Authorized Signatory", fontsize=9, fontname=fn_semi, color=(0.15, 0.18, 0.28))
    page.insert_text((390, 807), "LA ESFERA INFOTECH PRIVATE LIMITED", fontsize=7.8, fontname=fn_bold, color=(0.38, 0.22, 0.78))

    # Export document bytes and release PyMuPDF handle
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


# ==============================================================================
# EMPLOYEE'S OWN PAYSLIP LIST (get_employee_payslip_data)
# ==============================================================================
# Purpose: Retrieve an employee's persisted payslips for a financial year along
#          with YTD earnings, deductions, CTC totals, and percentage breakdown.
# Inputs: db (Session), emp_code (str), financial_year (str, e.g. '2026-2027').
# Outputs: Dict containing emp_code, financial_year, ytd_summary, and slips list.
# ==============================================================================
def get_employee_payslip_data(db: Session, emp_code: str, financial_year: str = "2026-2027"):
    """
    Returns actual persisted payslips for Employee Portal.
    DO NOT GENERATE FAKE PAYSLIPS IF NONE EXIST!
    """
    init_payslips_table(db)

    # Query persisted payslips ordered by Indian financial year (April=1 .. March=12)
    rows = db.execute(text("""
        SELECT * FROM payslips
        WHERE (emp_code = :code OR LOWER(emp_code) = LOWER(:code))
        AND financial_year = :fin_year
        ORDER BY year ASC, 
            CASE month
                WHEN 'April' THEN 1 WHEN 'May' THEN 2 WHEN 'June' THEN 3
                WHEN 'July' THEN 4 WHEN 'August' THEN 5 WHEN 'September' THEN 6
                WHEN 'October' THEN 7 WHEN 'November' THEN 8 WHEN 'December' THEN 9
                WHEN 'January' THEN 10 WHEN 'February' THEN 11 WHEN 'March' THEN 12
                ELSE 99
            END ASC
    """), {"code": emp_code, "fin_year": financial_year}).mappings().fetchall()

    # Accumulate YTD totals across all persisted payslips
    slips = []
    tot_gross = 0.0
    tot_net = 0.0
    tot_deductions = 0.0
    tot_contributions = 0.0
    tot_ctc = 0.0

    for r in rows:
        gross = float(r.get("gross_earnings") or 0.0)
        net = float(r.get("net_salary") or 0.0)
        ded = float(r.get("total_deductions") or 0.0)
        contrib = float(r.get("employer_contributions") or 0.0)
        ctc_val = float(r.get("ctc") or 0.0)

        tot_gross += gross
        tot_net += net
        tot_deductions += ded
        tot_contributions += contrib
        tot_ctc += ctc_val

        slips.append({
            "id": r.get("id"),
            "emp_code": r.get("emp_code"),
            "employee_name": r.get("employee_name"),
            "month": r.get("month"),
            "year": r.get("year"),
            "financial_year": r.get("financial_year"),
            "month_year": f"{r.get('month')} {r.get('year')}",
            "basic_salary": float(r.get("basic_salary") or 0.0),
            "hra": float(r.get("hra") or 0.0),
            "special_allowance": float(r.get("special_allowance") or 0.0),
            "gross_earnings": gross,
            "pf_deduction": float(r.get("pf_deduction") or 0.0),
            "pt_deduction": float(r.get("pt_deduction") or 0.0),
            "total_deductions": ded,
            "net_salary": net,
            "employer_pf": float(r.get("employer_pf") or 0.0),
            "employer_contributions": contrib,
            "ctc": ctc_val,
            "total_days": r.get("total_days") or 30,
            "paid_days": r.get("paid_days") or 30,
            "status": r.get("status") or "Paid",
            "generated_on": str(r.get("generated_on") or "")
        })

    # Compute YTD CTC composition percentages
    months_paid = len(slips)
    net_pct = round((tot_net / tot_ctc * 100), 1) if tot_ctc > 0 else 100.0
    ded_pct = round((tot_deductions / tot_ctc * 100), 1) if tot_ctc > 0 else 0.0
    contrib_pct = round((tot_contributions / tot_ctc * 100), 1) if tot_ctc > 0 else 0.0

    return {
        "emp_code": emp_code,
        "financial_year": financial_year,
        "ytd_summary": {
            "months_paid": months_paid,
            "gross_earnings": round(tot_gross, 2),
            "net_take_home": round(tot_net, 2),
            "employer_contributions": round(tot_contributions, 2),
            "total_ctc": round(tot_ctc, 2),
            "composition": {
                "net_pct": net_pct,
                "deductions_pct": ded_pct,
                "contributions_pct": contrib_pct
            }
        },
        "slips": slips
    }