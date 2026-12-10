# ==============================================================================
# File: test_auth_security.py
# Purpose: Unit tests for authentication security controls: requiring login on
#          password-change endpoints, blocking cross-account password changes,
#          and rejecting legacy master OTPs when no active OTP exists.
# Connected modules: app.api.v1.endpoints.auth, app.core.dependencies,
#                    app.services.auth_service, fastapi, unittest.
# ==============================================================================

# Standard library testing, lightweight object, and mocking utilities
import unittest
from types import SimpleNamespace
from unittest.mock import patch

# FastAPI framework types and test client
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

# Auth router, authentication dependency, and auth service under test
from app.api.v1.endpoints.auth import router as auth_router
from app.core.dependencies import get_current_user
from app.services import auth_service


# Mount only the auth router on an isolated FastAPI app for unit testing
app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")
client = TestClient(app)


# Purpose: Security regression tests for auth password-change endpoints and OTP verification.
# Inputs: Standard unittest.TestCase test runner context.
# Outputs: Test pass/fail assertions via unittest.
class AuthSecurityTests(unittest.TestCase):
    # Purpose: Ensure password recovery and first-password endpoints reject unauthenticated requests.
    # Inputs: self (AuthSecurityTests instance).
    # Outputs: None (asserts HTTP 401 for each tested endpoint).
    def test_password_change_requires_authentication(self):
        # Test both password-update endpoints without any auth credentials
        for endpoint in ("recover-password", "set-first-password"):
            with self.subTest(endpoint=endpoint):
                response = client.post(
                    f"/api/v1/auth/{endpoint}",
                    json={"email": "employee@example.com", "new_password": "NewPassword@2026"},
                )
                self.assertEqual(response.status_code, 401)

    # Purpose: Ensure an authenticated user cannot reset another employee's password.
    # Inputs: self (AuthSecurityTests instance).
    # Outputs: None (asserts HTTP 403 Forbidden).
    def test_password_change_cannot_target_another_account(self):
        # Simulate a logged-in user (EMP001) trying to change EMP002's password
        current_user = SimpleNamespace(email="employee@example.com", emp_code="EMP001")
        with patch.dict(app.dependency_overrides, {get_current_user: lambda: current_user}):
            response = client.post(
                "/api/v1/auth/recover-password",
                json={"email": "EMP002", "new_password": "NewPassword@2026"},
            )

        # Confirm cross-account password modification is forbidden
        self.assertEqual(response.status_code, 403)

    # Purpose: Ensure the legacy master OTP is rejected when no active OTP record exists.
    # Inputs: self (AuthSecurityTests instance).
    # Outputs: None (asserts HTTPException with status 400 is raised).
    def test_legacy_master_otp_is_rejected_without_active_code(self):
        # Minimal fake user returned by the mocked DB session
        user = SimpleNamespace(email="employee@example.com", emp_code="EMP001", role="employee")

        # Purpose: Minimal stub mimicking SQLAlchemy Query chaining for user lookup.
        # Inputs: Filter arguments (ignored).
        # Outputs: Self on filter(), stub user object on first().
        class FakeQuery:
            # Purpose: Return self so chained .filter(...).first() calls work.
            # Inputs: *_args (ignored filter expressions).
            # Outputs: FakeQuery instance.
            def filter(self, *_args):
                return self

            # Purpose: Return the fake user object as the query result.
            # Inputs: None.
            # Outputs: SimpleNamespace representing the user.
            def first(self):
                return user

        # Purpose: Minimal stub mimicking a SQLAlchemy Session for verify_user_otp.
        # Inputs: _model (ORM model class, ignored).
        # Outputs: FakeQuery instance.
        class FakeSession:
            # Purpose: Return a FakeQuery for any model query.
            # Inputs: _model (ORM model class, ignored).
            # Outputs: FakeQuery instance.
            def query(self, _model):
                return FakeQuery()

        # Patch get_latest_otp to return None and verify verify_user_otp raises 400
        with patch.object(auth_service, "get_latest_otp", return_value=None):
            with self.assertRaises(HTTPException) as exc:
                auth_service.verify_user_otp(FakeSession(), user.email, "123456")

        self.assertEqual(exc.exception.status_code, 400)
