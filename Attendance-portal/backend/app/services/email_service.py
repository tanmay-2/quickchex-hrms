# ==============================================================================
# Email & OTP Delivery Service (email_service.py)
# ==============================================================================
# Purpose: Generates 6-digit login OTPs and delivers verification emails using
# Microsoft Graph API as the primary sender with optional SMTP fallback.
# Connected modules/tables: app.services.graph_email_service (Graph API sender),
# smtplib (SMTP fallback), and environment variables loaded via python-dotenv.
# ==============================================================================

# Standard library and environment loader imports
import secrets
import os
from dotenv import load_dotenv

# Load environment variables from .env for email/SMTP settings
load_dotenv()

# Generates a cryptographically random 6-digit OTP string.
# Inputs: none. Output: 6-character numeric string.
def generate_otp():
    return f"{secrets.randbelow(900000) + 100000}"


# Sends an OTP verification email to the user, trying Microsoft Graph first and SMTP fallback second.
# Inputs: to_email (recipient address), otp (6-digit code). Output: True if sent, False otherwise.
def send_otp_email(to_email: str, otp: str):
    print("Sending email to:", to_email)
    
    # Try Microsoft Graph API first (recommended for corporate Outlook)
    try:
        from app.services.graph_email_service import send_email_via_graph
        graph_sent = send_email_via_graph(to_email, otp)
        if graph_sent:
            print("[GRAPH API] OTP email delivered successfully to:", to_email)
            return True
    except Exception as ge:
        print("[GRAPH API WARN]:", ge)

    # Read SMTP configuration for optional fallback delivery
    smtp_host = os.getenv("EMAIL_HOST")
    smtp_user = os.getenv("EMAIL_USER")
    smtp_pass = os.getenv("EMAIL_PASS")
    smtp_port = int(os.getenv("EMAIL_PORT", "587"))
    enable_smtp = os.getenv("ENABLE_SMTP_FALLBACK", "false").strip().lower() in ("true", "1")

    # Use SMTP only when fallback is enabled or a non-Office365 host is configured with full credentials
    if (enable_smtp or (smtp_host and "office365" not in smtp_host.lower())) and smtp_host and smtp_user and smtp_pass:
        try:
            # Import SMTP and MIME helpers lazily only when fallback runs
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart

            # Build HTML MIME email message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"Your Quickchex HRMS Verification Code: {otp}"
            msg["From"] = os.getenv("SENDER_EMAIL", smtp_user)
            msg["To"] = to_email

            html_body = f"""
            <div style="font-family: Arial, sans-serif; max-width: 500px; padding: 20px; border: 1px solid #e2e8f0; border-radius: 8px;">
                <h2 style="color: #4F46E5;">Quickchex HRMS Verification</h2>
                <p>Your one-time password (OTP) is:</p>
                <div style="font-size: 28px; font-weight: bold; letter-spacing: 4px; color: #1E293B; margin: 16px 0;">{otp}</div>
                <p style="color: #64748B; font-size: 13px;">This code will expire in 10 minutes. If you did not request this, please ignore this email.</p>
            </div>
            """
            msg.attach(MIMEText(html_body, "html"))

            # Connect over TLS, authenticate, and send the message
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            print("[SMTP] OTP email delivered via fallback SMTP to:", to_email)
            return True
        except Exception as se:
            print("[SMTP FALLBACK ERROR]:", se)

    # Both Graph API and SMTP fallback failed or were unavailable
    print("[EMAIL] Graph delivery failed and no alternative SMTP fallback was available.", flush=True)
    return False


def send_email_with_attachment(
    to_email: str,
    subject: str,
    html_body: str,
    attachment_bytes: bytes = None,
    attachment_filename: str = None,
):
    """Send an HTML email with an optional attachment to a single recipient (Graph first, SMTP fallback)."""
    try:
        from app.services.graph_email_service import send_html_email_via_graph
        if send_html_email_via_graph(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            attachment_bytes=attachment_bytes,
            attachment_filename=attachment_filename,
        ):
            return True
    except Exception as ge:
        print("[GRAPH API WARN]:", ge)

    smtp_host = os.getenv("EMAIL_HOST")
    smtp_user = os.getenv("EMAIL_USER")
    smtp_pass = os.getenv("EMAIL_PASS")
    smtp_port = int(os.getenv("EMAIL_PORT", "587"))
    enable_smtp = os.getenv("ENABLE_SMTP_FALLBACK", "false").strip().lower() in ("true", "1")

    if (enable_smtp or (smtp_host and "office365" not in smtp_host.lower())) and smtp_host and smtp_user and smtp_pass:
        try:
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            from email.mime.application import MIMEApplication

            msg = MIMEMultipart("mixed")
            msg["Subject"] = subject
            msg["From"] = os.getenv("SENDER_EMAIL", smtp_user)
            msg["To"] = to_email
            msg.attach(MIMEText(html_body, "html"))

            if attachment_bytes and attachment_filename:
                part = MIMEApplication(
                    attachment_bytes,
                    _subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
                part.add_header("Content-Disposition", "attachment", filename=attachment_filename)
                msg.attach(part)

            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return True
        except Exception as se:
            print("[SMTP FALLBACK ERROR]:", se)

    return False