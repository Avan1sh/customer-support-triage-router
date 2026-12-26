"""Phase 6 add-on - email notifications.

Run from PROJECT ROOT:
    $env:PYTHONPATH="."; python experiments\\16_email.py

With no SMTP_PASSWORD set, this runs in DRY-RUN and prints the composed emails.
Once you add a Gmail app password to .env, it will actually send to SMTP_USERNAME.
"""
import os
from app.notifications.email import send_reply_email, send_ticket_email

# Send the test to yourself if creds exist, else a placeholder for the dry-run.
to = os.getenv("SMTP_USERNAME") or "customer@example.com"

print("=== Case 1: normal ticket ===")
send_ticket_email(to=to, ticket_id=1234, escalated=False)

print("\n=== Case 2: escalated ticket ===")
send_ticket_email(to=to, ticket_id=1235, escalated=True)

print("\n=== Case 3: the reply, once an agent has approved it ===")
send_reply_email(
    to=to,
    ticket_id=1234,
    subject="Refund request for double charge",
    body="We're sorry about the double charge. We've logged the issue and will "
    "email you once your refund is processed.",
)
