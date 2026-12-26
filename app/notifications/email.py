"""Email notifications - confirm a new query, and send agent-approved replies.

Uses Python's STANDARD LIBRARY (smtplib + email.message) - no new dependency.
Config comes from the environment (12-factor). If credentials are missing or
EMAIL_ENABLED is false, it runs in DRY-RUN: the message is composed and printed
but not sent, so the whole app works with zero email setup.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage
from enum import Enum

from dotenv import load_dotenv

from app.observability.logger import get_logger

load_dotenv()  # ensure .env is read even when this module runs standalone
_log = get_logger()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", SMTP_USERNAME or "support@example.com")
EMAIL_ENABLED = os.getenv("EMAIL_ENABLED", "true").lower() == "true"
STORE_NAME = os.getenv("STORE_NAME", "Acme Store")


def is_email_configured() -> bool:
    """True only if we can ACTUALLY send (so the UI doesn't over-promise)."""
    return EMAIL_ENABLED and bool(SMTP_PASSWORD)


class Delivery(str, Enum):
    """What happened to one email."""

    SENT = "sent"
    NOT_CONFIGURED = "not_configured"  # dry-run: composed and logged only
    FAILED = "failed"


def _compose(to: str, subject: str, content: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = EMAIL_FROM
    msg["To"] = to
    msg.set_content(content)
    return msg


def send_ticket_email(to: str, ticket_id: int, escalated: bool) -> Delivery:
    """Confirm to the customer that their query was registered."""
    if escalated:
        next_step = (
            "Your query has been flagged for priority handling. A senior support "
            "specialist will personally reach out to you very shortly."
        )
    else:
        next_step = "A member of our team will reply to you by email."

    return _deliver(
        _compose(
            to,
            f"We've received your query (Ref #{ticket_id})",
            f"Hi,\n\n"
            f"Thank you for contacting {STORE_NAME} support. Your query has been "
            f"registered with reference number #{ticket_id}.\n\n"
            f"{next_step}\n\n"
            f"— {STORE_NAME} Support",
        ),
        ticket_id,
    )


def send_reply_email(to: str, ticket_id: int, subject: str, body: str) -> Delivery:
    """Send the customer a reply that an agent has reviewed."""
    return _deliver(
        _compose(
            to,
            f"{subject} (Ref #{ticket_id})",
            f"{body}\n\n— {STORE_NAME} Support",
        ),
        ticket_id,
    )


def _deliver(msg: EmailMessage, ticket_id: int) -> Delivery:
    """Send (or dry-run) one email. Never raises: the caller gets the outcome."""
    to = msg["To"]

    # DRY-RUN guard: no real send unless explicitly enabled AND a password exists.
    if not is_email_configured():
        _log.info(
            "email_dry_run",
            extra={"fields": {"to": to, "ticket_id": ticket_id,
                              "reason": "EMAIL_ENABLED off or SMTP_PASSWORD missing"}},
        )
        print("------- EMAIL (dry-run, not sent) -------")
        print(msg)
        print("-----------------------------------------")
        return Delivery.NOT_CONFIGURED

    try:
        ctx = ssl.create_default_context()
        if SMTP_PORT == 465:  # implicit TLS
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=20) as s:
                s.login(SMTP_USERNAME, SMTP_PASSWORD)
                s.send_message(msg)
        else:  # 587 / STARTTLS
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as s:
                s.starttls(context=ctx)
                s.login(SMTP_USERNAME, SMTP_PASSWORD)
                s.send_message(msg)
    except Exception:
        _log.error(
            "email_failed",
            extra={"fields": {"to": to, "ticket_id": ticket_id}},
            exc_info=True,
        )
        return Delivery.FAILED
    _log.info("email_sent", extra={"fields": {"to": to, "ticket_id": ticket_id}})
    return Delivery.SENT
