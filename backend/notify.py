"""Optional email and Google Chat. With nothing configured, nothing is sent."""
import smtplib
from email.message import EmailMessage

import requests
from flask import current_app


def send_html(recipient: str, subject: str, html_body: str) -> bool:
    cfg = current_app.config
    if not cfg.get("MAIL_SERVER") or not recipient:
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = cfg.get("MAIL_DEFAULT_SENDER") or cfg.get("MAIL_USERNAME")
    message["To"] = recipient
    message.set_content("Open this message in an HTML-capable mail client.")
    message.add_alternative(html_body, subtype="html")
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=10) as smtp:
            if cfg.get("MAIL_USE_TLS"):
                smtp.starttls()
            if cfg.get("MAIL_USERNAME"):
                smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("could not send email")
        return False


def post_chat(text: str) -> bool:
    url = current_app.config.get("GCHAT_WEBHOOK_URL")
    if not url:
        return False
    try:
        return requests.post(url, json={"text": text}, timeout=10).ok
    except requests.RequestException:
        current_app.logger.warning("could not post to chat")  # the URL is a secret
        return False
