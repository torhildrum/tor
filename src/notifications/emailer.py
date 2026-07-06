"""SMTP email notifications for dashboard alerts."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage


def send_email_alert(config: dict, subject: str, body: str) -> tuple[bool, str]:
    """Send an email alert using SMTP settings from ``config``.

    Required fields in ``config``:
    - smtp_host
    - smtp_port
    - to_email

    Optional fields:
    - from_email (defaults to username or to_email)
    - username
    - password
    - use_tls (default True)
    - use_ssl (default False)
    """
    host = (config.get("smtp_host") or "").strip()
    port = int(config.get("smtp_port") or 0)
    to_email = (config.get("to_email") or "").strip()
    username = (config.get("username") or "").strip()
    password = config.get("password") or ""
    use_tls = bool(config.get("use_tls", True))
    use_ssl = bool(config.get("use_ssl", False))

    if not host or not port or not to_email:
        return False, "Missing SMTP host/port/recipient configuration"

    from_email = (config.get("from_email") or username or to_email).strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email
    msg.set_content(body)

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=20) as server:
                if username:
                    server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                if use_tls:
                    server.starttls(context=ssl.create_default_context())
                if username:
                    server.login(username, password)
                server.send_message(msg)
        return True, f"Email sent to {to_email}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
