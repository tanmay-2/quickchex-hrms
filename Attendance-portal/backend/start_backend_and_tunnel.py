# ==============================================================================
# QUICKCHEX HRMS BACKEND - START_BACKEND_AND_TUNNEL.PY
# Path: Attendance-portal/backend/start_backend_and_tunnel.py
# Purpose: Launch Uvicorn on port 8000 and open a one-shot Cloudflare Quick Tunnel, saving the generated public URL to active_tunnel_url.txt.
# Connects to: app/main.py (Uvicorn port 8000), cloudflared.exe, and active_tunnel_url.txt.
# ==============================================================================

# Import subprocess, sys, os, time, and re for process startup, path handling, timing, and URL regex matching.
import subprocess, sys, os, time, re

# Define paths to the backend directory, virtualenv Python executable, and cloudflared binary.
backend_dir = r"f:\Tanmay\Quickchex\Attendance-portal\backend"
python_exe = os.path.join(backend_dir, ".venv", "Scripts", "python.exe")
cloudflared_exe = os.path.join(backend_dir, "cloudflared.exe")

# Start the FastAPI Uvicorn server asynchronously on localhost port 8000.
print("Starting Uvicorn backend on port 8000...")
uvicorn_proc = subprocess.Popen(
    [python_exe, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
    cwd=backend_dir,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL
)

# Wait 3 seconds for Uvicorn to bind to port 8000, then print its process ID.
time.sleep(3)
print("Uvicorn PID:", uvicorn_proc.pid)

# Start Cloudflare Quick Tunnel forwarding traffic to http://127.0.0.1:8000.
print("Starting Cloudflare Tunnel...")
cf_proc = subprocess.Popen(
    [cloudflared_exe, "tunnel", "--url", "http://127.0.0.1:8000", "--no-autoupdate"],
    cwd=backend_dir,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    bufsize=1
)

# Read cloudflared logs for up to 30 seconds until the public trycloudflare.com URL appears.
tunnel_url = None
start_time = time.time()
while time.time() - start_time < 30:
    line = cf_proc.stdout.readline()
    # Sleep briefly if no new output line is available yet.
    if not line:
        time.sleep(0.5)
        continue
    # Search each log line for a https://...trycloudflare.com public URL.
    match = re.search(r'https://[a-zA-Z0-9-]+\.trycloudflare\.com', line)
    if match:
        tunnel_url = match.group(0)
        break

# If a tunnel URL was found, print it prominently and save it to active_tunnel_url.txt.
if tunnel_url:
    print(f"\n==========================================")
    print(f"TUNNEL LIVE: {tunnel_url}")
    print(f"==========================================\n")
    with open(os.path.join(backend_dir, "active_tunnel_url.txt"), "w") as f:
        f.write(tunnel_url)
else:
    # Warn if cloudflared did not emit a tunnel URL within the 30-second window.
    print("Could not find tunnel URL within 30 seconds.")

