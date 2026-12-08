import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.auth_config import AuthSettings
from app.auth_store import AuthStore, RESET_LIFETIME

logger = logging.getLogger(__name__)


def send_reset_email(settings: AuthSettings, recipient: str, link: str) -> None:
    message = EmailMessage()
    message["Subject"] = "Reset your CampusPrint password"
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message.set_content(
        f"Open this link to set a new CampusPrint password:\n\n{link}\n\n"
        f"The link expires in {RESET_LIFETIME // 60} minutes. If you did not request it, ignore this email."
    )
    context = ssl.create_default_context()
    connection = (
        smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10, context=context)
        if settings.smtp_security == "tls"
        else smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
    )
    with connection as smtp:
        if settings.smtp_security == "starttls":
            smtp.starttls(context=context)
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def deliver_reset(accounts: AuthStore, email: str) -> None:
    token = accounts.issue_reset(email)
    if token is None:
        return
    settings = accounts.settings
    try:
        send_reset_email(settings, email, f"{settings.origin}/reset-password#token={token}")
    except (OSError, smtplib.SMTPException, ValueError):
        accounts.discard_reset(token)
        logger.warning("CampusPrint password reset email could not be delivered")
