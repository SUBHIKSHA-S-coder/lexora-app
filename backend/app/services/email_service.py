"""
app/services/email_service.py
Sends Lexora's e-mails (password-reset links and decision / review notices).

Providers, chosen with EMAIL_PROVIDER:
  brevo   - Brevo transactional e-mail API over HTTPS (BREVO_API_KEY). Works on hosts that block SMTP ports.
  resend  - Resend e-mail API over HTTPS (RESEND_API_KEY). The sender must use a domain verified in Resend.
  smtp    - any SMTP server (SMTP_HOST ...). Blocked on many free hosts (ports 25/465/587).
  none    - never send.
  auto    - (default) the first one configured: Brevo key, then Resend key, then SMTP_HOST.

The HTTP providers use only the Python standard library (urllib), so no new package is needed.
When no provider is configured nothing is sent and the caller falls back to logging the link.
Errors are logged (never the API key) and never shown to the person asking for a reset.
"""
import html
import json
import logging
import re
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr

from app.config import settings

log = logging.getLogger(__name__)

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
RESEND_URL = "https://api.resend.com/emails"


def active_provider() -> str:
    """The provider that will actually be used: brevo | resend | smtp | none."""
    choice = (settings.email_provider or "auto").lower()
    if choice == "none":
        return "none"
    if choice == "brevo":
        return "brevo" if settings.brevo_api_key else "none"
    if choice == "resend":
        return "resend" if settings.resend_api_key else "none"
    if choice == "smtp":
        return "smtp" if settings.smtp_host else "none"
    if settings.brevo_api_key:
        return "brevo"
    if settings.resend_api_key:
        return "resend"
    if settings.smtp_host:
        return "smtp"
    return "none"


def email_enabled() -> bool:
    return active_provider() != "none"


def sender() -> tuple[str, str]:
    """(display name, address). EMAIL_FROM_ADDRESS wins; otherwise SMTP_FROM ("Name <address>") is used."""
    name, addr = parseaddr(settings.smtp_from or "")
    if settings.email_from_address:
        addr = settings.email_from_address.strip()
    name = (settings.email_from_name or name or settings.app_name).strip()
    return name, addr


def to_html(text: str) -> str:
    """Plain text -> simple HTML: escaped, line breaks kept, links clickable."""
    out = html.escape(text)
    out = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', out)
    return ("<div style=\"font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#1f2937\">"
            + out.replace("\n", "<br>") + "</div>")


def _post_json(url: str, headers: dict, payload: dict) -> int:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=settings.email_timeout) as resp:
        return resp.status


def _send_brevo(to: str, subject: str, text: str) -> None:
    name, addr = sender()
    payload = {"sender": {"name": name, "email": addr}, "to": [{"email": to}], "subject": subject,
               "textContent": text, "htmlContent": to_html(text)}
    status = _post_json(BREVO_URL, {"api-key": settings.brevo_api_key}, payload)
    if status not in (200, 201, 202):
        raise RuntimeError(f"Brevo answered HTTP {status}")


def _send_resend(to: str, subject: str, text: str) -> None:
    name, addr = sender()
    payload = {"from": f"{name} <{addr}>", "to": [to], "subject": subject, "text": text, "html": to_html(text)}
    status = _post_json(RESEND_URL, {"Authorization": f"Bearer {settings.resend_api_key}"}, payload)
    if status not in (200, 201, 202):
        raise RuntimeError(f"Resend answered HTTP {status}")


def _send_smtp(to: str, subject: str, text: str) -> None:
    name, addr = sender()
    msg = EmailMessage()
    msg["From"] = f"{name} <{addr}>" if addr else settings.smtp_from
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(text)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.email_timeout) as s:
        if settings.smtp_tls:
            s.starttls()
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


SENDERS = {"brevo": _send_brevo, "resend": _send_resend, "smtp": _send_smtp}


def send_email(to: str, subject: str, text: str) -> bool:
    provider = active_provider()
    if provider == "none":
        return False
    try:
        SENDERS[provider](to, subject, text)
        log.info("E-mail sent via %s to %s: %s", provider, to, subject)
        return True
    except urllib.error.HTTPError as e:   # the provider's own reason (e.g. sender not verified), never the key
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        log.error("Could not send e-mail via %s to %s: HTTP %s %s", provider, to, e.code, detail)
        return False
    except Exception as e:  # never reveal mail errors to the person asking for a reset
        log.error("Could not send e-mail via %s to %s: %s", provider, to, e)
        return False
