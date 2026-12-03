"""Sends email through SMTP with a verified TLS connection."""
import os
import smtplib
import ssl
from email.message import EmailMessage


def mail_ready() -> bool:
    return bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"))


def send_mail(to: str, subject: str, text: str) -> None:
    user = os.environ["SMTP_USER"]
    msg = EmailMessage()
    msg["From"] = f"Vishing Shield <{user}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    with smtplib.SMTP(host, 587, timeout=15) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(user, os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)
