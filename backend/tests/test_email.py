"""E-mail delivery over the Brevo / Resend HTTP APIs and the password-reset flow that uses it.
No real e-mail is sent: urllib.request.urlopen is replaced and the outgoing request is inspected."""
import json
import urllib.error
from urllib.parse import parse_qs, urlparse

import pytest

from app.config import settings
from app.services import email_service


class _Resp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def outbox(monkeypatch):
    """Capture every HTTP request the e-mail service makes; answer 201 like Brevo."""
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append({"url": req.full_url, "headers": {k.lower(): v for k, v in req.header_items()},
                     "body": json.loads(req.data.decode("utf-8")), "timeout": timeout})
        return _Resp(201)

    monkeypatch.setattr(email_service.urllib.request, "urlopen", fake_urlopen)
    for k, v in {"email_provider": "auto", "brevo_api_key": "", "resend_api_key": "", "smtp_host": "",
                 "email_from_address": "lexora.workflow@gmail.com", "email_from_name": "Lexora"}.items():
        monkeypatch.setattr(settings, k, v)
    return sent


def test_provider_choice(outbox, monkeypatch):
    assert email_service.active_provider() == "none" and not email_service.email_enabled()
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    assert email_service.active_provider() == "smtp"
    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    assert email_service.active_provider() == "resend"
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    assert email_service.active_provider() == "brevo"                 # auto: Brevo first
    monkeypatch.setattr(settings, "email_provider", "resend")
    assert email_service.active_provider() == "resend"
    monkeypatch.setattr(settings, "email_provider", "none")
    assert not email_service.email_enabled()
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "")
    assert email_service.active_provider() == "none"                  # chosen but no key: nothing is sent


def test_brevo_request(outbox, monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    assert email_service.send_email("jaya@lexora-demo.in", "Hello", "Line 1\nOpen https://x.test/a?b=1&c=2")
    req = outbox[-1]
    assert req["url"] == "https://api.brevo.com/v3/smtp/email"
    assert req["headers"]["api-key"] == "xkeysib-test" and req["headers"]["content-type"] == "application/json"
    body = req["body"]
    assert body["sender"] == {"name": "Lexora", "email": "lexora.workflow@gmail.com"}
    assert body["to"] == [{"email": "jaya@lexora-demo.in"}] and body["subject"] == "Hello"
    assert body["textContent"].startswith("Line 1")
    assert '<a href="https://x.test/a?b=1&amp;c=2">' in body["htmlContent"] and "<br>" in body["htmlContent"]


def test_resend_request(outbox, monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    assert email_service.send_email("a@b.test", "Hi", "<b>not html</b>")
    req = outbox[-1]
    assert req["url"] == "https://api.resend.com/emails"
    assert req["headers"]["authorization"] == "Bearer re_test"
    assert req["body"]["from"] == "Lexora <lexora.workflow@gmail.com>" and req["body"]["to"] == ["a@b.test"]
    assert "&lt;b&gt;" in req["body"]["html"]                          # user text is escaped in the HTML part


def test_sender_falls_back_to_smtp_from(monkeypatch):
    monkeypatch.setattr(settings, "email_from_address", "")
    monkeypatch.setattr(settings, "email_from_name", "")
    monkeypatch.setattr(settings, "smtp_from", "Lexora Mail <mail@company.test>")
    assert email_service.sender() == ("Lexora Mail", "mail@company.test")


def test_provider_errors_are_logged_not_raised(outbox, monkeypatch, caplog):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-secret")

    def refuse(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)

    monkeypatch.setattr(email_service.urllib.request, "urlopen", refuse)
    assert email_service.send_email("a@b.test", "Hi", "x") is False
    assert "xkeysib-secret" not in caplog.text                         # the API key never reaches the log


def _link(outbox):
    text = outbox[-1]["body"]["textContent"]
    return next(w for w in text.split() if "/reset-password?token=" in w)


def test_password_reset_by_email(client, admin, outbox, monkeypatch):
    """Forgot password -> the link arrives by e-mail (not on screen) -> it sets a new password, once."""
    r = client.post("/api/users", headers=admin, json={"name": "Mail Reset", "email": "mail.reset@lexora-demo.in",
                                                        "password": "Before9pass", "role": "employee"})
    assert r.status_code in (201, 409), r.text
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    r = client.post("/api/auth/forgot-password", json={"email": "mail.reset@lexora-demo.in"})
    assert r.status_code == 200 and "dev_reset_link" not in r.json()     # delivered by e-mail, not shown on screen
    mail = outbox[-1]["body"]
    assert mail["to"] == [{"email": "mail.reset@lexora-demo.in"}] and mail["subject"] == "Reset your Lexora password"
    token = parse_qs(urlparse(_link(outbox)).query)["token"][0]
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "Reset9pass"}).status_code == 200
    ok = client.post("/api/auth/login", json={"email": "mail.reset@lexora-demo.in", "password": "Reset9pass"})
    assert ok.status_code == 200
    old = client.post("/api/auth/login", json={"email": "mail.reset@lexora-demo.in", "password": "Before9pass"})
    assert old.status_code == 401
    again = client.post("/api/auth/reset-password", json={"token": token, "new_password": "Other9pass"})
    assert again.status_code == 422                                       # single use


def test_unknown_email_sends_nothing(client, employees, outbox, monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test")
    before = len(outbox)
    r = client.post("/api/auth/forgot-password", json={"email": "ghost2@lexora-demo.in"})
    assert r.status_code == 200 and len(outbox) == before
