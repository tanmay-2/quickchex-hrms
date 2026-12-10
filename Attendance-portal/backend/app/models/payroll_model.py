# ==============================================================================
# File: Attendance-portal/backend/app/models/payroll_model.py
# Purpose: Defines SQLAlchemy ORM models for employee payroll profiles, payslips,
#          organization payroll settings, monthly payroll runs, intern conversions,
#          and per-employee payroll calculation records.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to tables: payroll_profiles, payslips, payroll_settings, payroll_runs,
#     intern_conversion_records, payroll_records
# ==============================================================================

# Import SQLAlchemy column types, SQL functions, constraints, and shared ORM Base
from sqlalchemy import Column, Integer, String, Numeric, Date, DateTime, Boolean, Text, func, UniqueConstraint
from app.db.base import Base

# Purpose: Store each employee's fixed salary structure, statutory flags, and CTC breakdown.
# Inputs: Employee code and compensation/deduction column values on instantiation.
# Outputs: PayrollProfile ORM instance mapped to the 'payroll_profiles' table.
class PayrollProfile(Base):
    # Target database table name
    __tablename__ = "payroll_profiles"

    # Primary key and unique employee code identifier
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), unique=True, index=True, nullable=False)

    # Fixed monthly earning components
    basic_salary = Column(Numeric(12, 2), default=0.00)
    hra = Column(Numeric(12, 2), default=0.00)
    special_allowance = Column(Numeric(12, 2), default=0.00)
    gross_salary = Column(Numeric(12, 2), default=0.00)

    # Recurring employee deductions, taxes, arrears, and net pay
    pf_deduction = Column(Numeric(12, 2), default=0.00)
    pt_deduction = Column(Numeric(12, 2), default=0.00)
    other_deductions = Column(Numeric(12, 2), default=0.00)
    tds = Column(Numeric(12, 2), default=0.00)
    lwf = Column(Numeric(12, 2), default=0.00)
    arrears = Column(Numeric(12, 2), default=0.00)
    esic = Column(Numeric(12, 2), default=0.00)
    net_salary = Column(Numeric(12, 2), default=0.00)

    # Employer-side contributions and total Cost to Company (CTC)
    employer_pf = Column(Numeric(12, 2), default=0.00)
    employer_contributions = Column(Numeric(12, 2), default=0.00)
    ctc = Column(Numeric(12, 2), default=0.00)

    # Pay schedule, setup status, and statutory applicability flags
    pay_frequency = Column(String(50), default="Monthly")
    effective_date = Column(Date, nullable=True)
    status = Column(String(50), default="Payroll Setup Required")
    pt_applicable = Column(Boolean, default=True)
    pf_applicable = Column(Boolean, default=False)

    # Record creation and modification timestamps
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# Purpose: Store generated monthly payslip snapshots per employee.
# Inputs: Employee identifier, pay period (month, year, financial_year), and salary totals.
# Outputs: Payslip ORM instance mapped to the 'payslips' table.
class Payslip(Base):
    # Target database table name
    __tablename__ = "payslips"

    # Primary key, employee details, and pay period identifiers
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), nullable=False, index=True)
    employee_name = Column(String(150), nullable=True)
    month = Column(String(20), nullable=False)
    year = Column(Integer, nullable=False)
    financial_year = Column(String(20), nullable=False)

    # Prorated earnings, deductions, net salary, and employer CTC components
    basic_salary = Column(Numeric(12, 2), default=0.00)
    hra = Column(Numeric(12, 2), default=0.00)
    special_allowance = Column(Numeric(12, 2), default=0.00)
    gross_earnings = Column(Numeric(12, 2), default=0.00)
    pf_deduction = Column(Numeric(12, 2), default=0.00)
    pt_deduction = Column(Numeric(12, 2), default=200.00)
    total_deductions = Column(Numeric(12, 2), default=0.00)
    net_salary = Column(Numeric(12, 2), default=0.00)
    employer_pf = Column(Numeric(12, 2), default=0.00)
    employer_contributions = Column(Numeric(12, 2), default=0.00)
    ctc = Column(Numeric(12, 2), default=0.00)

    # Paid day counts, payout status, and generation/creation timestamps
    total_days = Column(Integer, default=30)
    paid_days = Column(Integer, default=30)
    status = Column(String(50), default="Paid")
    generated_on = Column(Date, server_default=func.current_date())
    created_at = Column(DateTime, server_default=func.now())

    # Enforce one payslip per employee for a given month and year
    __table_args__ = (
        UniqueConstraint("emp_code", "month", "year", name="unique_emp_month_year"),
    )


# Purpose: Store global organization-wide payroll rules, statutory rates, and leave pay policies.
# Inputs: Configuration flags, rates, and thresholds for payroll calculation.
# Outputs: PayrollSetting ORM instance mapped to the 'payroll_settings' table.
class PayrollSetting(Base):
    # Target database table name
    __tablename__ = "payroll_settings"

    # Primary key and day-count basis used for salary proration
    id = Column(Integer, primary_key=True, index=True)
    salary_day_basis = Column(String(50), default="Calendar Days")

    # Professional Tax (PT) and Provident Fund (PF) statutory rules
    pt_enabled = Column(Boolean, default=True)
    pt_amount = Column(Numeric(10, 2), default=200.00)
    pf_applicable = Column(Boolean, default=False)
    pf_wages_basis = Column(String(50), default="Basic + DA")
    pf_employee_percent = Column(Numeric(5, 2), default=12.00)
    pf_employer_percent = Column(Numeric(5, 2), default=12.00)
    pf_wage_ceiling = Column(Numeric(12, 2), default=15000.00)

    # Intern eligibility, leave quotas, and paid/unpaid day policies
    intern_eligibility_months = Column(Integer, default=6)
    intern_conversion_mode = Column(String(50), default="Manual HR Approval")
    intern_paid_leave_enabled = Column(Boolean, default=False)
    intern_paid_leave_quota = Column(Numeric(5, 1), default=0.0)
    intern_unpaid_leave_enabled = Column(Boolean, default=True)
    employee_paid_leave_enabled = Column(Boolean, default=True)
    weekly_off_paid = Column(Boolean, default=True)
    paid_holiday_paid = Column(Boolean, default=True)
    allow_negative_salary = Column(Boolean, default=False)

    # Last update timestamp and editor identifier
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(100), default="Admin")


# Purpose: Track monthly payroll batch runs, summary totals, and approval lifecycle metadata.
# Inputs: Month, year, calendar days, and aggregated payroll summary totals.
# Outputs: PayrollRun ORM instance mapped to the 'payroll_runs' table.
class PayrollRun(Base):
    # Target database table name
    __tablename__ = "payroll_runs"

    # Primary key, payroll period, calendar days, and run workflow status
    id = Column(Integer, primary_key=True, index=True)
    month = Column(String(20), nullable=False)
    year = Column(Integer, nullable=False)
    calendar_days = Column(Integer, default=30)
    status = Column(String(50), default="Draft")  # Draft, Calculated, Under Review, Finalized, Reopened

    # Aggregated headcount, earnings, deductions, net payout, and exception counts
    total_employees = Column(Integer, default=0)
    total_interns = Column(Integer, default=0)
    total_gross = Column(Numeric(14, 2), default=0.00)
    total_lop = Column(Numeric(14, 2), default=0.00)
    total_pt = Column(Numeric(14, 2), default=0.00)
    total_other_deductions = Column(Numeric(14, 2), default=0.00)
    total_net = Column(Numeric(14, 2), default=0.00)
    total_exceptions = Column(Integer, default=0)

    # Lifecycle timestamps and actor audit fields
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    finalized_at = Column(DateTime, nullable=True)
    finalized_by = Column(String(100), nullable=True)
    reopened_at = Column(DateTime, nullable=True)
    reopened_by = Column(String(100), nullable=True)

    # Enforce one payroll run record per month and year
    __table_args__ = (
        UniqueConstraint("month", "year", name="unique_payroll_run_month_year"),
    )


# Purpose: Record intern-to-regular-employee conversion eligibility and HR decisions.
# Inputs: Intern employee code, joining/eligibility dates, and HR decision metadata.
# Outputs: InternConversionRecord ORM instance mapped to 'intern_conversion_records'.
class InternConversionRecord(Base):
    # Target database table name
    __tablename__ = "intern_conversion_records"

    # Primary key, intern code, and internship eligibility dates
    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String(50), nullable=False, index=True)
    joining_date = Column(Date, nullable=True)
    internship_period_months = Column(Integer, default=6)
    eligibility_date = Column(Date, nullable=True)

    # HR conversion decision, effective/extension dates, notes, and audit fields
    decision = Column(String(50), default="Pending HR Review")  # Pending HR Review, Converted, Extended, Not Converted
    effective_employee_date = Column(Date, nullable=True)
    extension_months = Column(Integer, default=0)
    notes = Column(Text, nullable=True)
    decided_by = Column(String(100), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# Purpose: Store per-employee monthly payroll calculation results, attendance day counts,
#          prorated earnings, statutory deductions, and validation exceptions.
# Inputs: Period, employee snapshot, attendance counts, salary components, and deductions.
# Outputs: PayrollRecord ORM instance mapped to the 'payroll_records' table.
class PayrollRecord(Base):
    # Target database table name
    __tablename__ = "payroll_records"

    # Primary key, payroll period, and employee organizational snapshot
    id = Column(Integer, primary_key=True, index=True)
    month = Column(String(20), nullable=False)
    year = Column(Integer, nullable=False)
    emp_code = Column(String(50), nullable=False, index=True)
    employee_name = Column(String(150), nullable=True)
    department = Column(String(100), nullable=True)
    designation = Column(String(100), nullable=True)
    worker_type = Column(String(50), default="Regular Employee")  # Regular Employee, Intern
    employment_status = Column(String(50), default="Active")
    joining_date = Column(Date, nullable=True)
    last_working_date = Column(Date, nullable=True)

    # Intern conversion tracking and base monthly/daily compensation
    conversion_status = Column(String(50), default="N/A")
    conversion_date = Column(Date, nullable=True)
    monthly_compensation = Column(Numeric(12, 2), default=0.00)
    calendar_days = Column(Integer, default=30)
    eligible_days = Column(Integer, default=30)
    daily_salary = Column(Numeric(12, 4), default=0.0000)

    # Attendance day breakdown and Loss-of-Pay (LOP) calculation fields
    present_days = Column(Numeric(6, 2), default=0.00)
    half_days = Column(Numeric(6, 2), default=0.00)
    paid_leave_days = Column(Numeric(6, 2), default=0.00)
    unpaid_leave_days = Column(Numeric(6, 2), default=0.00)
    weekly_off_days = Column(Numeric(6, 2), default=0.00)
    holiday_days = Column(Numeric(6, 2), default=0.00)
    absent_days = Column(Numeric(6, 2), default=0.00)
    paid_equivalent_days = Column(Numeric(6, 2), default=0.00)
    lop_days = Column(Numeric(6, 2), default=0.00)
    lop_deduction = Column(Numeric(12, 2), default=0.00)
    # Detailed Salary Components & Allowances (Fixed Structure)
    basic_salary = Column(Numeric(12, 2), default=0.00)
    hra = Column(Numeric(12, 2), default=0.00)
    special_allowance = Column(Numeric(12, 2), default=0.00)  # Flexi Allowance / Other Allowance
    
    # Earned Salary Components (prorated by paid days / calendar days)
    earn_basic = Column(Numeric(12, 2), default=0.00)
    earn_hra = Column(Numeric(12, 2), default=0.00)
    earn_special_allowance = Column(Numeric(12, 2), default=0.00)
    
    # Statutory & Configured Deductions
    pf_applicable = Column(Boolean, default=False)
    pf_wages = Column(Numeric(12, 2), default=0.00)
    pf_deduction = Column(Numeric(12, 2), default=0.00)
    esic_deduction = Column(Numeric(12, 2), default=0.00)
    tds_deduction = Column(Numeric(12, 2), default=0.00)
    lwf_deduction = Column(Numeric(12, 2), default=0.00)
    arrears = Column(Numeric(12, 2), default=0.00)

    # Professional Tax (PT), miscellaneous deductions, and final net salary
    pt_applicable = Column(Boolean, default=True)
    pt_deduction = Column(Numeric(12, 2), default=0.00)
    other_deductions = Column(Numeric(12, 2), default=0.00)
    net_salary = Column(Numeric(12, 2), default=0.00)

    # Calculation status, exception messages, notes, and timestamps
    status = Column(String(50), default="Calculated")
    exceptions = Column(Text, nullable=True)
    calculation_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    # Enforce one payroll calculation record per employee per month and year
    __table_args__ = (
        UniqueConstraint("emp_code", "month", "year", name="unique_payroll_record_emp_month_year"),
    )

