# ==============================================================================
# QUICKCHEX HRMS BACKEND - TEST_AUTH_FLOW.PY
# Path: Attendance-portal/backend/test_auth_flow.py
# Purpose: Integration test verifying default-password login, OTP validation, legacy OTP rejection, unauthenticated/cross-account reset rejection, and password update rules.
# Connects to: app/main.py (FastAPI TestClient), app/db/session.py (SessionLocal), app/models/profile_model.py, app/core/security.py, and app/repositories/otp_repo.py.
# Primary Functions:
#   • run_tests()
# ==============================================================================

# Import os and sys to place backend root on sys.path before importing app modules.
import os
import sys

# Ensure backend root directory is importable.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import FastAPI TestClient and backend app/DB/OTP/security dependencies.
from fastapi.testclient import TestClient
from app.main import app
from app.db.session import SessionLocal
from app.models.profile_model import Profile
from app.core.security import hash_password
from app.repositories.otp_repo import get_latest_otp

# Instantiate a synchronous in-process test client against the FastAPI app.
client = TestClient(app)

# Function: run_tests
# Purpose: Run end-to-end authentication tests across login, OTP verification, authorization checks, password validation, and DB cleanup.
# Inputs: None.
# Outputs: None (raises AssertionError if any endpoint status/payload fails expectation).
def run_tests():
    print("\n--- TEST 1: Login with default password Welcome@123 ---")
    # Verify Admin, Manager, and Employee accounts can sign in with default onboarding password.
    roles_to_test = [
        ("Admin", "aaquib.k@laesfera.co", "Welcome@123"),
        ("Manager", "kevin.john@laesfera.co", "Welcome@123"),
        ("Employee", "janhavi.s@laesfera.co", "Welcome@123")
    ]

    for role_name, email, pwd in roles_to_test:
        resp = client.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        print(f"[{role_name}] Login status: {resp.status_code}")
        assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
        data = resp.json()
        print(f"[{role_name}] must_change_password: {data.get('must_change_password')}")
        assert data.get("must_change_password") is True, f"Expected must_change_password=True for {email}"

    print("\n--- TEST 2: Verify OTP returns must_change_password = True ---")
    # Overwrite the latest OTP stored in DB with a known test value ("654321") so verify-otp can be tested offline.
    db = SessionLocal()
    try:
        otp_record = get_latest_otp(db, "janhavi.s@laesfera.co")
        assert otp_record, "Expected the login flow to store an OTP"
        otp_record.otp = "654321"
        db.commit()
    finally:
        db.close()

    # Confirm the old hardcoded fallback OTP ("123456") is rejected with 400.
    invalid_otp_resp = client.post("/api/v1/auth/verify-otp", json={
        "email": "janhavi.s@laesfera.co",
        "otp": "123456"
    })
    assert invalid_otp_resp.status_code == 400, "The legacy master OTP must be rejected"

    # Confirm the valid OTP returns a bearer access token and must_change_password=True.
    otp_resp = client.post("/api/v1/auth/verify-otp", json={
        "email": "janhavi.s@laesfera.co",
        "otp": "654321"
    })
    print(f"Verify OTP status: {otp_resp.status_code}")
    assert otp_resp.status_code == 200, f"OTP verification failed: {otp_resp.text}"
    otp_data = otp_resp.json()
    print(f"Token received: {'Yes' if otp_data.get('access_token') else 'No'}")
    print(f"must_change_password in OTP response: {otp_data.get('must_change_password')}")
    assert otp_data.get("must_change_password") is True, "must_change_password was not True in OTP response"

    print("\n--- TEST 3: Password Reset Requires Authentication ---")
    # Confirm unauthenticated password reset requests fail with 401.
    reset_payload = {
        "email": "janhavi.s@laesfera.co",
        "new_password": "JanhaviNew@2026"
    }
    unauthenticated_resp = client.post("/api/v1/auth/recover-password", json=reset_payload)
    assert unauthenticated_resp.status_code == 401, "Password reset must require an access token"

    # Prepare bearer header for authenticated requests from Janhavi's token.
    auth_headers = {"Authorization": f"Bearer {otp_data['access_token']}"}

    # Confirm one user cannot reset another emp_code's password (403 Forbidden).
    cross_account_resp = client.post(
        "/api/v1/auth/recover-password",
        json={"email": "EMP002", "new_password": "JanhaviNew@2026"},
        headers=auth_headers
    )
    assert cross_account_resp.status_code == 403, "A user must not reset another account's password"

    print("\n--- TEST 4: Authenticated Password Validation ---")
    # 3a: Reject reusing the default onboarding password Welcome@123.
    bad_resp1 = client.post("/api/v1/auth/recover-password", json={
        "email": "janhavi.s@laesfera.co",
        "new_password": "Welcome@123"
    }, headers=auth_headers)
    print(f"Reject default password 'Welcome@123' status: {bad_resp1.status_code} ({bad_resp1.json().get('detail')})")
    assert bad_resp1.status_code == 400, "Should reject Welcome@123"

    # 3b: Reject passwords shorter than the 6-character minimum.
    bad_resp2 = client.post("/api/v1/auth/recover-password", json={
        "email": "janhavi.s@laesfera.co",
        "new_password": "123"
    }, headers=auth_headers)
    print(f"Reject short password (< 6 chars) status: {bad_resp2.status_code} ({bad_resp2.json().get('detail')})")
    assert bad_resp2.status_code == 400, "Should reject short password"

    # 3c: Confirm valid password reset by own emp_code succeeds and clears must_change_password.
    good_resp = client.post("/api/v1/auth/recover-password", json={
        "email": "EMP001",
        "new_password": "JanhaviNew@2026"
    }, headers=auth_headers)
    print(f"Update by emp_code EMP001 status: {good_resp.status_code}")
    assert good_resp.status_code == 200, f"Failed updating password: {good_resp.text}"
    good_data = good_resp.json()
    assert good_data.get("must_change_password") is False

    # Verify change persisted in PostgreSQL, then restore EMP001 back to Welcome@123 for repeatable test runs.
    db = SessionLocal()
    try:
        user = db.query(Profile).filter(Profile.emp_code == "EMP001").first()
        print(f"DB verification: user.must_change_password is {user.must_change_password}")
        assert user.must_change_password is False

        # Reset EMP001 back to Welcome@123 / must_change_password=True after test verification.
        user.password_hash = hash_password("Welcome@123")
        user.must_change_password = True
        db.commit()
        print("EMP001 reset back to Welcome@123 / must_change_password=True for testing.")
    finally:
        db.close()

    print("\n[ALL TESTS PASSED SUCCESSFULLY!]")

# Execute the auth flow suite when run directly.
if __name__ == "__main__":
    run_tests()
