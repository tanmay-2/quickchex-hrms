# ==============================================================================
# QUICKCHEX HRMS BACKEND - CONSTANTS.PY
# Path: Attendance-portal/backend/app/core/constants.py
# Purpose: Defines canonical role name constants used across authentication and
#          role-based access control checks.
# Connects to: Imported by auth/permission modules and API endpoints.
# ==============================================================================

# Standard role label strings used for user authorization checks
# Administrator role with full system access
ADMIN = "Admin"
# Manager role for department and team approvals
MANAGER = "Manager"
# Team Lead role for shift oversight and first-level approvals
TL = "TL"
# Standard employee role for daily attendance and self-service
EMPLOYEE = "Employee"
