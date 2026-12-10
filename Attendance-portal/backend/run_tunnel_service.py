# ==============================================================================
# QUICKCHEX HRMS BACKEND - RUN_TUNNEL_SERVICE.PY
# Path: Attendance-portal/backend/run_tunnel_service.py
# Purpose: Keep the local Uvicorn backend and Cloudflare Quick Tunnel running continuously, watch health every 30s, and sync new tunnel URLs to Vercel config.
# Connects to: app/main.py (Uvicorn port 8000), cloudflared.exe, active_tunnel_url.txt, tunnel_service.log, and Frontend/hrms-frontend/vercel.json.
# Primary Functions:
#   • log()
#   • is_port_in_use()
#   • is_url_alive()
#   • update_frontend_with_tunnel_url()
#   • run_single_session()
#   • main()
# ==============================================================================

# Import subprocess and sys/os to launch Uvicorn, cloudflared, and git commands and manage Windows file paths.
import subprocess
import sys
import os
# Import time, re, and urllib.request for timestamps/sleeps, URL regex extraction, and health checks.
import time
import re
import urllib.request

# Absolute paths to the backend folder, repository root, Python interpreter, and cloudflared binary.
backend_dir = r"f:\Tanmay\Quickchex\Attendance-portal\backend"
repo_root = r"f:\Tanmay\Quickchex"
python_exe = os.path.join(backend_dir, ".venv", "Scripts", "python.exe")
cloudflared_exe = os.path.join(backend_dir, "cloudflared.exe")
# Output paths for tracking the current tunnel URL, service logs, and frontend config files.
active_url_file = os.path.join(backend_dir, "active_tunnel_url.txt")
log_file = os.path.join(backend_dir, "tunnel_service.log")
api_client_file = os.path.join(repo_root, "Frontend", "hrms-frontend", "src", "services", "apiClient.js")
vercel_json_file = os.path.join(repo_root, "Frontend", "hrms-frontend", "vercel.json")

# Function: log
# Purpose: Print a timestamped status message to stdout and append it to tunnel_service.log.
# Inputs: msg (str message text).
# Outputs: None.
def log(msg):
    # Format current wall-clock timestamp and output line.
    timestamp = time.strftime("[%Y-%m-%d %H:%M:%S]")
    line = f"{timestamp} {msg}\n"
    print(line, end="", flush=True)
    # Append line to disk log, ignoring file-write errors if the log is locked.
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass

# Function: is_port_in_use
# Purpose: Check whether a local TCP port (such as Uvicorn's port 8000) is already listening.
# Inputs: port (int TCP port number on 127.0.0.1).
# Outputs: True if connection succeeds, otherwise False.
def is_port_in_use(port):
    # Open a short-lived IPv4 TCP socket to test whether port 8000 responds.
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

# Function: is_url_alive
# Purpose: Send an HTTP GET request to `<url>/health` to verify the public tunnel still reaches the backend.
# Inputs: url (str base tunnel URL).
# Outputs: True if HTTP status 200 is returned within 8 seconds, otherwise False.
def is_url_alive(url):
    # Probe the backend health endpoint through the public tunnel URL.
    try:
        req = urllib.request.Request(f"{url}/health", headers={"User-Agent": "QuickchexTunnelMonitor/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status == 200
    except Exception:
        return False

# Function: update_frontend_with_tunnel_url
# Purpose: Replace old trycloudflare.com destinations in vercel.json and push the updated config to main so Vercel redeploys.
# Inputs: new_url (str newly generated trycloudflare.com URL).
# Outputs: None.
def update_frontend_with_tunnel_url(new_url):
    log(f"Updating Vercel cloud proxy with new tunnel URL: {new_url}")

    # 1. Update vercel.json rewrite destinations when the file exists.
    if os.path.exists(vercel_json_file):
        with open(vercel_json_file, "r", encoding="utf-8") as f:
            v_content = f.read()

        # Replace any previous random trycloudflare.com subdomain with the active tunnel URL.
        updated_v = re.sub(
            r'https://[a-zA-Z0-9-]+\.trycloudflare\.com',
            new_url,
            v_content
        )
        with open(vercel_json_file, "w", encoding="utf-8") as f:
            f.write(updated_v)
        log("Updated vercel.json successfully.")

    # 2. Commit and push vercel.json to GitHub main so Vercel picks up the new proxy target.
    try:
        log("Pushing updated cloud proxy configuration to GitHub...")
        subprocess.run(
            ["git", "add", "Frontend/hrms-frontend/vercel.json"],
            cwd=repo_root,
            check=True,
            capture_output=True
        )
        commit_res = subprocess.run(
            ["git", "commit", "-m", f"chore(tunnel): auto-sync Vercel cloud proxy to {new_url}"],
            cwd=repo_root,
            capture_output=True,
            text=True
        )
        # Only push if git created a new commit rather than reporting a clean tree.
        if "nothing to commit" not in commit_res.stdout:
            subprocess.run(["git", "push", "origin", "main"], cwd=repo_root, check=True, capture_output=True)
            log("Pushed to GitHub successfully! Vercel is auto-deploying the new cloud proxy route.")
        else:
            log("GitHub already up-to-date with this URL.")
    except Exception as e:
        log(f"Warning: Failed to git push URL: {e}")

# Function: run_single_session
# Purpose: Start Uvicorn (if not running) and cloudflared, monitor stdout for the public URL, restart Uvicorn on crash, and break if the tunnel dies.
# Inputs: None.
# Outputs: None (returns when cloudflared exits or fails two consecutive health checks).
def run_single_session():
    # Terminate any orphaned cloudflared processes from prior runs before opening a fresh tunnel.
    try:
        subprocess.run(["taskkill", "/F", "/IM", "cloudflared.exe"], capture_output=True)
    except Exception:
        pass

    # 1. Ensure Uvicorn backend server is listening on port 8000.
    uvicorn_proc = None
    if not is_port_in_use(8000):
        log("Starting Uvicorn backend on port 8000...")
        uvicorn_proc = subprocess.Popen(
            [python_exe, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=backend_dir
        )
    else:
        log("Uvicorn is already active on port 8000.")

    # Wait briefly for Uvicorn to finish booting before starting the tunnel.
    time.sleep(3)

    # 2. Start Cloudflare Quick Tunnel pointing to local port 8000 and stream its output.
    log("Starting Cloudflare Tunnel...")
    cf_proc = subprocess.Popen(
        [cloudflared_exe, "tunnel", "--url", "http://127.0.0.1:8000", "--no-autoupdate"],
        cwd=backend_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1
    )

    # Load the previously saved tunnel URL so we only push to GitHub when the URL actually changes.
    tunnel_url = None
    old_url = None
    if os.path.exists(active_url_file):
        try:
            with open(active_url_file, "r", encoding="utf-8") as f:
                old_url = f.read().strip()
        except Exception:
            pass

    # Track watchdog timing and consecutive health check failures.
    last_health_check = time.time()
    fail_count = 0

    # Monitor both Uvicorn and cloudflared continuously until the tunnel session must restart.
    while True:
        # Restart Uvicorn automatically if this script launched it and it exited unexpectedly.
        if uvicorn_proc and uvicorn_proc.poll() is not None:
            log("Uvicorn backend stopped unexpectedly. Restarting on port 8000...")
            uvicorn_proc = subprocess.Popen(
                [python_exe, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
                cwd=backend_dir
            )

        # Break out of the loop to restart the whole session if cloudflared exited.
        if cf_proc.poll() is not None:
            log("Cloudflare process exited. Will restart session...")
            break

        # Read tunnel logs to capture the newly allocated trycloudflare.com URL.
        line = cf_proc.stdout.readline()
        if line:
            match = re.search(r'https://[a-zA-Z0-9-]+\.trycloudflare\.com', line)
            if match:
                detected_url = match.group(0)
                # Ignore Cloudflare's generic API domain and react only to a new tunnel hostname.
                if detected_url != "https://api.trycloudflare.com" and detected_url != tunnel_url:
                    tunnel_url = detected_url
                    log(f">>> ACTIVE TUNNEL URL DETECTED: {tunnel_url} <<<")

                    # Save the active tunnel URL to disk for local inspection and future restarts.
                    with open(active_url_file, "w", encoding="utf-8") as f:
                        f.write(tunnel_url)

                    # Sync Vercel config only if the assigned URL changed from the previous run.
                    if tunnel_url != old_url:
                        update_frontend_with_tunnel_url(tunnel_url)
                        old_url = tunnel_url
                    else:
                        log("Active URL matches existing configuration. No sync needed.")

        # Watchdog: every 30s check if tunnel is alive, restarting after 2 failed probes.
        if tunnel_url and (time.time() - last_health_check > 30):
            last_health_check = time.time()
            if not is_url_alive(tunnel_url):
                fail_count += 1
                log(f"Tunnel health check warning ({fail_count}/2) for {tunnel_url}")
                if fail_count >= 2:
                    log("Tunnel unreachable (network/sleep change detected). Restarting tunnel...")
                    # Terminate gracefully first, then force-kill if cloudflared hangs.
                    try:
                        cf_proc.terminate()
                        cf_proc.wait(timeout=3)
                    except Exception:
                        try:
                            cf_proc.kill()
                        except Exception:
                            pass
                    break
            else:
                # Reset failure counter whenever /health responds with HTTP 200.
                fail_count = 0

        # Brief sleep to keep the polling loop lightweight on CPU.
        time.sleep(0.1)

    # Clean termination before returning to outer restart loop.
    try:
        cf_proc.terminate()
        cf_proc.wait(timeout=2)
    except Exception:
        pass

# Function: main
# Purpose: Forever supervise run_single_session(), catching unexpected errors and restarting after 5 seconds.
# Inputs: None.
# Outputs: None (infinite supervisor loop).
def main():
    log("=== Quickchex Backend & Tunnel Auto-Runner Starting ===")
    while True:
        try:
            run_single_session()
        except Exception as e:
            log(f"Unexpected error in tunnel session: {e}")
        log("Restarting session in 5 seconds...")
        time.sleep(5)

# Start the tunnel watchdog daemon when invoked directly.
if __name__ == "__main__":
    main()
