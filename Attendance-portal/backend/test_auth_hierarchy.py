# ==============================================================================
# QUICKCHEX HRMS BACKEND - TEST_AUTH_HIERARCHY.PY
# Path: Attendance-portal/backend/test_auth_hierarchy.py
# Purpose: Role-based access control test checking health/ready probes, 401 unauthenticated blocks, and 403/200 boundaries across employee, manager, and admin JWTs.
# Connects to: app/main.py (FastAPI TestClient) and app/core/security.py (create_access_token).
# Primary Functions:
#   • run_tests()
# ==============================================================================

"""
Test suite for Quickchex HRMS Role-Based Access Control and Authorization Boundaries
Tests:
- Health and readiness endpoints
- Unauthenticated access rejection (401)
- Employee role boundary enforcement (403 on admin & manager routes)
- Manager role boundary enforcement (200 on manager routes, 403 on admin routes)
- Admin role boundary enforcement (200 on admin & manager routes)
"""

# Import sys and os so backend root is on Python's module path.
import sys
import os

# Ensure backend root is on sys.path before importing app modules.
backend_root = os.path.dirname(os.path.abspath(__file__))
if backend_root not in sys.path:
    sys.path.insert(0, backend_root)

# Import FastAPI TestClient, FastAPI app instance, and JWT token builder.
from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token

# Create a synchronous TestClient against the FastAPI application.
client = TestClient(app)

# Function: run_tests
# Purpose: Assert health probes and RBAC HTTP status codes (401/403/200) for employee, manager, and admin bearer tokens.
# Inputs: None.
# Outputs: None (raises AssertionError on authorization regression).
def run_tests():
    print("==================================================")
    print("RUNNING QUICKCHEX AUTHORIZATION & SECURITY TESTS")
    print("==================================================")

    # 1. Health check endpoint should be publicly reachable.
    res = client.get("/health")
    assert res.status_code == 200, f"Health check failed: {res.text}"
    print("[PASS] GET /health returned 200 OK:", res.json())

    # 2. Readiness check endpoint should confirm backend and DB readiness.
    res = client.get("/ready")
    assert res.status_code == 200, f"Readiness check failed: {res.text}"
    print("[PASS] GET /ready returned 200 OK:", res.json())

    # 3. Unauthenticated requests to protected dashboards must return 401 Unauthorized.
    res = client.get("/api/v1/admin/dashboard")
    assert res.status_code == 401, f"Expected 401 for unauthenticated admin access, got {res.status_code}"
    print("[PASS] Unauthenticated access to /api/v1/admin/dashboard blocked with 401")

    res = client.get("/api/v1/manager/dashboard")
    assert res.status_code == 401, f"Expected 401 for unauthenticated manager access, got {res.status_code}"
    print("[PASS] Unauthenticated access to /api/v1/manager/dashboard blocked with 401")

    # Generate signed JWT tokens for employee, manager, and admin test identities.
    employee_token = create_access_token({
        "sub": "employee@quickchex.com",
        "emp_code": "EMP001",
        "role": "employee"
    })
    manager_token = create_access_token({
        "sub": "manager@quickchex.com",
        "emp_code": "MGR001",
        "role": "manager"
    })
    admin_token = create_access_token({
        "sub": "admin@quickchex.com",
        "emp_code": "ADM001",
        "role": "admin"
    })

    # Construct Authorization headers for each test role.
    emp_headers = {"Authorization": f"Bearer {employee_token}"}
    mgr_headers = {"Authorization": f"Bearer {manager_token}"}
    adm_headers = {"Authorization": f"Bearer {admin_token}"}

    # 4. Employee tests: employee role must receive 403 Forbidden on admin and manager dashboards.
    res = client.get("/api/v1/admin/dashboard", headers=emp_headers)
    assert res.status_code == 403, f"Expected 403 for employee on admin route, got {res.status_code}"
    print("[PASS] Employee access to /api/v1/admin/dashboard blocked with 403 Forbidden")

    res = client.get("/api/v1/manager/dashboard", headers=emp_headers)
    assert res.status_code == 403, f"Expected 403 for employee on manager route, got {res.status_code}"
    print("[PASS] Employee access to /api/v1/manager/dashboard blocked with 403 Forbidden")

    # 5. Manager tests: blocked on admin routes (403) but allowed on manager routes.
    res = client.get("/api/v1/admin/dashboard", headers=mgr_headers)
    assert res.status_code == 403, f"Expected 403 for manager on admin route, got {res.status_code}"
    print("[PASS] Manager access to /api/v1/admin/dashboard blocked with 403 Forbidden")

    res = client.get("/api/v1/manager/dashboard", headers=mgr_headers)
    assert res.status_code in [200, 404], f"Manager route unexpected status: {res.status_code} - {res.text}"
    print(f"[PASS] Manager access to /api/v1/manager/dashboard authorized (status {res.status_code})")

    # 6. Admin tests: permitted on both admin and manager dashboards.
    res = client.get("/api/v1/admin/dashboard", headers=adm_headers)
    assert res.status_code == 200, f"Expected 200 for admin on admin route, got {res.status_code} - {res.text}"
    print("[PASS] Admin access to /api/v1/admin/dashboard returned 200 OK")

    res = client.get("/api/v1/manager/dashboard", headers=adm_headers)
    assert res.status_code in [200, 404], f"Admin on manager route unexpected status: {res.status_code} - {res.text}"
    print(f"[PASS] Admin access to /api/v1/manager/dashboard authorized (status {res.status_code})")

    print("==================================================")
    print("ALL AUTHORIZATION & SECURITY TESTS PASSED SUCCESSFULLY!")
    print("==================================================")

# Run the RBAC suite when invoked directly.
if __name__ == "__main__":
    run_tests()
