# ==============================================================================
# Microsoft Graph Email Service (graph_email_service.py)
# ==============================================================================
# Purpose: Acquires and caches Microsoft Graph OAuth app tokens and sends
# formatted HTML OTP emails via the Outlook Graph sendMail API.
# Connected modules/tables: Called by app.services.email_service; connects to
# login.microsoftonline.com and graph.microsoft.com using .env credentials.
# ==============================================================================

# HTTP client, environment, and datetime imports
import requests
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv

# Load Microsoft Azure AD / Outlook credentials from .env
load_dotenv()

# Azure AD app credentials and sender mailbox configuration
TENANT_ID = os.getenv("TENANT_ID") or os.getenv("OUTLOOK_TENANT_ID")
CLIENT_ID = os.getenv("CLIENT_ID") or os.getenv("OUTLOOK_CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET") or os.getenv("OUTLOOK_CLIENT_SECRET")
SENDER_EMAIL = os.getenv("SENDER_EMAIL") or "hrms@laesfera.co"
# In-memory cached access token and expiry timestamp
_access_token = None
_token_expires_at = datetime.min



# Gets a cached Microsoft Graph access token or requests a new one using client credentials.
# Inputs: none. Output: bearer token string or None on failure.
def get_access_token():
    global _access_token, _token_expires_at
    # Return cached token if still valid
    if _access_token and datetime.utcnow() < _token_expires_at:
        return _access_token

    # Build Azure AD token endpoint and client-credentials payload
    url = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"

    payload = {
        "client_id": CLIENT_ID,
        "scope": "https://graph.microsoft.com/.default",
        "client_secret": CLIENT_SECRET,
        "grant_type": "client_credentials",
    }

    # Request a fresh OAuth access token from Microsoft
    response = requests.post(url, data=payload, timeout=10)

    if response.status_code != 200:
        print("Token Error:", response.text)
        return None

    # Cache the token for 50 minutes (before Microsoft's 60-minute expiry)
    _access_token = response.json().get("access_token")
    _token_expires_at = datetime.utcnow() + timedelta(minutes=50)
    return _access_token


# Sends an HTML OTP verification email using the Microsoft Graph sendMail endpoint.
# Inputs: to_email (recipient email), otp (verification code). Output: True on HTTP 202, else False.
def send_email_via_graph(to_email: str, otp: str):
    # Acquire Graph API bearer token
    access_token = get_access_token()

    if not access_token:
        print("Failed to get access token from Microsoft Graph API")
        return False

    # Target the configured sender mailbox on Microsoft Graph
    sender = SENDER_EMAIL or "aicogni@laesfera.co"
    url = f"https://graph.microsoft.com/v1.0/users/{sender}/sendMail"

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }

    # Construct the Graph sendMail JSON payload with HTML OTP template
    body = {
        "message": {
            "subject": f"Your Quickchex SSO Verification Code ({datetime.utcnow().strftime('%Y%m%d%H%M%S')}): {otp}",
            "body": {
                "contentType": "HTML",
                "content": f"""
                    <div style="font-family: Arial, sans-serif; max-width: 520px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px; background-color: #ffffff;">
                        <h2 style="color: #4f46e5; margin-top: 0;">Identity Verification Code</h2>
                        <p style="color: #334155; font-size: 15px;">Your single sign-on verification code for <b>Quickchex HRMS</b> is:</p>
                        <div style="background-color: #f1f5f9; border-radius: 8px; padding: 16px; text-align: center; margin: 20px 0;">
                            <span style="font-size: 32px; font-weight: bold; letter-spacing: 6px; color: #0f172a;">{otp}</span>
                        </div>
                        <p style="color: #64748b; font-size: 13px;">This code is valid for 10 minutes. If you did not request this login, please ignore this email.</p>
                        <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;" />
                        <p style="color: #94a3b8; font-size: 12px; text-align: center;">Sent from <b>hrms@laesfera.co (ERA)</b> via Microsoft Outlook Graph API</p>
                    </div>
                """
            },
            "toRecipients": [
                {
                    "emailAddress": {
                        "address": to_email
                    }
                }
            ]
        }
    }

    # Post the sendMail request and check for 202 Accepted
    response = requests.post(url, headers=headers, json=body, timeout=10)

    if response.status_code == 202:
        print(f"Email sent successfully to {to_email} via Graph API (Sender: {sender})")
        return True
    else:
        print("Graph Email Error:", response.text)
        return False


def send_html_email_via_graph(
    to_email: str,
    subject: str,
    html_body: str,
    attachment_bytes: bytes = None,
    attachment_filename: str = None,
    content_type: str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
):
    """Send an HTML email (with optional single attachment) to one recipient via Microsoft Graph."""
    import base64

    access_token = get_access_token()
    if not access_token:
        print("Failed to get access token from Microsoft Graph API")
        return False

    sender = SENDER_EMAIL or "aicogni@laesfera.co"
    url = f"https://graph.microsoft.com/v1.0/users/{sender}/sendMail"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    message = {
        "subject": subject,
        "body": {
            "contentType": "HTML",
            "content": html_body,
        },
        "toRecipients": [
            {"emailAddress": {"address": to_email}}
        ],
    }

    if attachment_bytes and attachment_filename:
        message["attachments"] = [
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": attachment_filename,
                "contentType": content_type,
                "contentBytes": base64.b64encode(attachment_bytes).decode("ascii"),
            }
        ]

    response = requests.post(url, headers=headers, json={"message": message}, timeout=15)
    if response.status_code == 202:
        print(f"Email sent successfully to {to_email} via Graph API (Sender: {sender})")
        return True
    print("Graph Email Error:", response.status_code, response.text)
    return False