# ==============================================================================
# QUICKCHEX HRMS BACKEND - VERIFY_ROUTES.PY
# Path: Attendance-portal/backend/verify_routes.py
# Purpose: Diagnostic script that prints every HTTP method and URL path registered on the FastAPI app sorted by path.
# Connects to: app/main.py (FastAPI app instance).
# ==============================================================================

# Import the instantiated FastAPI application with all mounted routers and compat endpoints.
from app.main import app

# Collect formatted "<METHODS> <PATH>" strings for every route exposing a URL path.
routes = []
for r in app.routes:
    if hasattr(r, "path"):
        methods = ",".join(r.methods) if hasattr(r, "methods") and r.methods else ""
        routes.append(f"{methods:10} {r.path}")

# Sort routes alphabetically by URL path and print each registered endpoint.
routes.sort(key=lambda x: x.split()[1] if len(x.split()) > 1 else x)
for r in routes:
    print(r)
