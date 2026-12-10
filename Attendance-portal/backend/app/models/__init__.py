# Central registry that imports all SQLAlchemy ORM models so `Base.metadata` discovers every table.
# Connected to: all model modules under `app.models.*` and database initialization (`app.db.init_db`).

"""
Quickchex HRMS Models Registry
Ensures all SQLAlchemy declarative models are loaded and mapped into the registry.
"""

# Employee profiles, attendance, leave, and regularization models
from app.models.profile_model import Profile
from app.models.monthly_sheet_model import MonthlySheet
from app.models.attendance import Attendance
from app.models.leave import LeaveRequest, Holiday, LeaveBalance
from app.models.regularization import Regularization

# Payroll profiles, settings, runs, payslips, and conversion models
from app.models.payroll_model import (
    PayrollProfile,
    Payslip,
    PayrollSetting,
    PayrollRun,
    InternConversionRecord,
    PayrollRecord,
)

# Resignation, work-location settings, authentication, and RBAC models
from app.models.resignation import ResignationRequest
from app.models.work_location import ClientSite, AttendanceSettings, EmployeeWorkModeAssignment
from app.models.otp import OTP
from app.models.user import User
from app.models.role import Role

# Daily tasks, support tickets, policies, documents, calendar, and notification models
from app.models.task_model import DailyTask
from app.models.ticket_model import Ticket
from app.models.policy_model import Policy
from app.models.document import EmployeeDocument
from app.models.organization_calendar import OrganizationCalendar
from app.models.notification_model import Notification

# Public symbols exported when importing `app.models`
__all__ = [
    "Profile",
    "MonthlySheet",
    "Attendance",
    "LeaveRequest",
    "Holiday",
    "LeaveBalance",
    "Regularization",
    "PayrollProfile",
    "Payslip",
    "PayrollSetting",
    "PayrollRun",
    "InternConversionRecord",
    "PayrollRecord",
    "ResignationRequest",
    "ClientSite",
    "AttendanceSettings",
    "EmployeeWorkModeAssignment",
    "OTP",
    "User",
    "Role",
    "DailyTask",
    "Ticket",
    "Policy",
    "EmployeeDocument",
    "OrganizationCalendar",
    "Notification",
]
