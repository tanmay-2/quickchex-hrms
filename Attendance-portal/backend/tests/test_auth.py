# ==============================================================================
# File: test_auth.py
# Purpose: Integration tests for the authentication login endpoint, checking
#          both unauthorized and valid username login responses.
# Connected modules: fastapi.testclient.TestClient, app.main.app,
#                    /api/v1/auth/login endpoint, and user records in the DB.
# ==============================================================================

# Import FastAPI test client and main application instance
from fastapi.testclient import TestClient
from app.main import app

# Create a reusable test client for making HTTP requests against the FastAPI app
client = TestClient(app)


# Purpose: Verify login rejects an unknown username with HTTP 401.
# Inputs: None (uses the module-level TestClient).
# Outputs: None (raises AssertionError if status code or detail mismatches).
def test_login_unauthorized():
    # Send login request with a username that does not exist
    response = client.post("/api/v1/auth/login", json={
        "username": "unknown_user"
    })

    # Confirm the API denies access with 401 and the expected error message
    assert response.status_code == 401
    assert response.json()["detail"] == "Unauthorized User"


# Purpose: Verify login succeeds with HTTP 200 for a valid existing user.
# Inputs: None (uses the module-level TestClient).
# Outputs: None (raises AssertionError if status code or response body mismatches).
def test_login_success():
    # Send login request for a user expected to exist in the database
    response = client.post("/api/v1/auth/login", json={
        "username": "abhishek"
    })

    # Confirm login succeeds and returns a message in the JSON payload
    assert response.status_code == 200
    assert "message" in response.json()