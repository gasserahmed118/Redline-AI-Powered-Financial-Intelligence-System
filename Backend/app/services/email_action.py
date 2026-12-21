from email.message import EmailMessage

import aiosmtplib

from app.config import get_settings


def email_delivery_configured() -> bool:
    """True only when a real SMTP endpoint is reachable. Localhost demos are not connected."""
    settings = get_settings()
    host = (settings.smtp_host or "").strip().lower()
    if not host or host in {"localhost", "127.0.0.1"}:
        return False
    return True


async def send_email(to: list[str], subject: str, body: str) -> dict:
    if not to:
        return {"status": "not_connected", "fake": True, "reason": "No recipients selected"}
    if not email_delivery_configured():
        return {
            "status": "not_connected",
            "fake": True,
            "reason": "Email delivery is not connected",
            "message": "Email delivery is not connected",
        }
    msg = EmailMessage()
    msg["From"] = "redline@localhost"
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    settings = get_settings()
    try:
        await aiosmtplib.send(msg, hostname=settings.smtp_host, port=settings.smtp_port, timeout=5)
        return {"status": "sent", "fake": False}
    except Exception as exc:
        return {
            "status": "not_connected",
            "fake": True,
            "reason": str(exc),
            "message": "Email delivery is not connected",
        }
