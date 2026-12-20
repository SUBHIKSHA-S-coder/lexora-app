"""
Sign-in pages, database sessions + refresh cookies, sign-in history, lockout, password reset,
user administration and the activity log.
"""
from urllib.parse import parse_qs, urlparse

from tests.conftest import CLIENT, EMP_PASSWORD, LEAVE_TEXT, login, make_docx, upload


def _login_raw(client, email, password, portal="employee"):
    return client.post("/api/auth/login", json={"email": email, "password": password, "portal": portal})


def _register(client, email, password="Start1234"):
    r = client.post("/api/auth/register", json={"name": "Test Person", "email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_wrong_portal_is_refused(client, employees):
    r = _login_raw(client, "admin@lexora-demo.in", "Admin@12345", "employee")
    assert r.status_code == 401 and "administrator page" in r.json()["detail"]
    r = _login_raw(client, "jaya@lexora-demo.in", EMP_PASSWORD, "admin")
    assert r.status_code == 401 and r.json()["code"] == "wrong_portal"


def test_refresh_cookie_rotates_and_logout_ends_session(client, employees):
    r = _login_raw(client, "subhiksha@lexora-demo.in", EMP_PASSWORD)
    cookie = r.cookies.get("lexora_refresh")
    assert cookie and "httponly" in r.headers["set-cookie"].lower()
    access = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.post("/api/auth/refresh").status_code == 403                      # CSRF header missing
    r2 = client.post("/api/auth/refresh", headers=CLIENT)
    assert r2.status_code == 200 and r2.cookies.get("lexora_refresh") != cookie       # rotated
    client.cookies.clear()
    replay = client.post("/api/auth/refresh", headers={**CLIENT, "Cookie": f"lexora_refresh={cookie}"})
    assert replay.status_code == 401                                                   # old token no longer works
    assert client.post("/api/auth/logout", headers={**access, **CLIENT}).status_code == 204
    assert client.get("/api/auth/me", headers=access).status_code == 401              # session ended server-side


def test_unified_sign_in_redirects_by_role(client, admin, employees):
    """The single sign-in page sends no portal: each user lands on their own role's dashboard."""
    r = client.post("/api/auth/login", json={"email": "ADMIN@lexora-demo.in", "password": "Admin@12345"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
    r = client.post("/api/auth/login", json={"email": "jaya@lexora-demo.in", "password": EMP_PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "employee"
    bad = client.post("/api/auth/login", json={"email": "jaya@lexora-demo.in", "password": "wrong-one-1"})
    assert bad.status_code == 401 and bad.json()["code"] == "wrong_password"
    assert client.post("/api/auth/login", json={"email": "nobody@lexora-demo.in", "password": "x"}).json()["code"] == "unknown_email"


def test_sign_up_validates_and_persists(client, admin):
    body = {"name": "New Starter", "email": "new.starter@lexora-demo.in", "password": "Welcome123"}
    mismatch = client.post("/api/auth/register", json={**body, "confirm_password": "Welcome124"})
    assert mismatch.status_code == 422 and "do not match" in str(mismatch.json()["detail"])
    weak = client.post("/api/auth/register", json={**body, "password": "short", "confirm_password": "short"})
    assert weak.status_code == 422
    ok = client.post("/api/auth/register", json={**body, "confirm_password": "Welcome123"})
    assert ok.status_code == 201 and ok.json()["user"]["role"] == "employee"
    dup = client.post("/api/auth/register", json={**body, "email": "NEW.starter@lexora-demo.in", "confirm_password": "Welcome123"})
    assert dup.status_code == 409
    again = client.post("/api/auth/login", json={"email": body["email"], "password": body["password"]})
    assert again.status_code == 200 and again.json()["user"]["name"] == "New Starter"


def test_every_attempt_is_recorded(client, admin, employees):
    _login_raw(client, "nobody@lexora-demo.in", "whatever1")
    rows = client.get("/api/auth/login-history?page_size=50", headers=admin).json()["items"]
    assert ("nobody@lexora-demo.in", "unknown_email") in {(r["email"], r["reason"]) for r in rows if not r["success"]}
    ok = next(r for r in rows if r["success"])
    assert ok["ip_address"] and ok["portal"] in ("admin", "employee")


def test_employee_sees_only_own_history_and_sessions(client, jaya):
    me = client.get("/api/auth/me", headers=jaya).json()
    assert all(r["user_id"] == me["id"] for r in client.get("/api/auth/login-history", headers=jaya).json()["items"])
    sessions = client.get("/api/auth/sessions", headers=jaya).json()
    assert sessions and any(s["current"] for s in sessions)
    assert client.get("/api/auth/login-stats", headers=jaya).status_code == 403


def test_lockout_then_reset_password(client, admin):
    _register(client, "locky@lexora-demo.in")
    for _ in range(5):
        assert _login_raw(client, "locky@lexora-demo.in", "wrong-pass-1").status_code == 401
    r = _login_raw(client, "locky@lexora-demo.in", "Start1234")
    assert r.status_code == 401 and r.json()["code"] == "locked"
    r = client.post("/api/auth/forgot-password", json={"email": "locky@lexora-demo.in"})
    token = parse_qs(urlparse(r.json()["dev_reset_link"]).query)["token"][0]
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "weak"}).status_code == 422
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "Brand9new"}).status_code == 200
    assert _login_raw(client, "locky@lexora-demo.in", "Brand9new").status_code == 200   # reset also unlocks
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "Other9new"}).status_code == 422


def test_forgot_password_does_not_reveal_accounts(client, employees):
    a = client.post("/api/auth/forgot-password", json={"email": "ghost@lexora-demo.in"}).json()
    b = client.post("/api/auth/forgot-password", json={"email": "jaya@lexora-demo.in"}).json()
    assert a["message"] == b["message"] and "dev_reset_link" not in a


def test_admin_user_management(client, admin):
    h = _register(client, "temp@lexora-demo.in")
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    deps = client.post("/api/departments", headers=admin, json={"name": "Quality Assurance"}).json()
    r = client.patch(f"/api/users/{uid}", headers=admin, json={"department_id": deps["id"], "name": "Temp Person"})
    assert r.json()["department"]["name"] == "Quality Assurance"
    listed = {d["name"]: d for d in client.get("/api/departments", headers=admin).json()}
    assert listed["Quality Assurance"]["users"] == 1                                 # head-count, not the relationship
    renamed = client.patch(f"/api/departments/{deps['id']}", headers=admin, json={"name": "Quality Assurance"}).json()
    assert renamed["users"] == 1
    assert client.delete(f"/api/departments/{deps['id']}", headers=admin).status_code == 409   # still in use
    assert client.post(f"/api/users/{uid}/reset-password", headers=admin, json={"new_password": "Given1234"}).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401                 # sessions revoked by the reset
    h = login(client, "temp@lexora-demo.in", "Given1234")
    assert client.patch(f"/api/users/{uid}/status", headers=admin, json={"is_active": False}).json()["is_active"] is False
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert _login_raw(client, "temp@lexora-demo.in", "Given1234").json()["code"] == "inactive"
    me = client.get("/api/auth/me", headers=admin).json()
    assert client.patch(f"/api/users/{me['id']}/status", headers=admin, json={"is_active": False}).status_code == 403
    users = client.get("/api/users?q=temp", headers=admin).json()
    assert users["total"] == 1 and users["items"][0]["is_active"] is False


def test_policy_is_stored_validated_and_audited(client, admin, jaya):
    r = client.put("/api/settings/policy", headers=admin, json={"low_confidence": 0.9})
    assert r.status_code == 422
    assert client.put("/api/settings/policy", headers=admin, json={"nope": 1}).status_code == 422
    r = client.put("/api/settings/policy", headers=admin, json={"leave_max_auto_days": 12})
    assert r.status_code == 200 and r.json()["changed"] == ["leave_max_auto_days"]
    assert client.get("/api/settings/policy", headers=jaya).json()["values"]["leave_max_auto_days"] == 12
    log = client.get("/api/reports/audit?category=settings", headers=admin).json()["items"]
    assert any("leave_max_auto_days: 10 -> 12" in (a["details"] or "") for a in log)
    client.put("/api/settings/policy", headers=admin, json={"leave_max_auto_days": 10})


def test_activity_is_recorded(client, admin, jaya, subhiksha):
    mine = upload(client, jaya, "act.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    other = upload(client, subhiksha, "act2.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    client.get(f"/api/documents/{mine['id']}", headers=jaya)
    client.get(f"/api/documents/{other['id']}", headers=jaya)
    log = client.get("/api/reports/audit?page_size=100", headers=admin).json()["items"]
    actions = {(a["action"], a["entity_id"]) for a in log}
    assert {("document.upload", mine["id"]), ("document.view", mine["id"]), ("document.view_failed", other["id"])} <= actions
    assert all(a["request_id"] for a in log[:5])
    assert client.get("/api/reports/audit", headers=jaya).status_code == 403


def test_per_ip_rate_limit_on_sign_in(client, monkeypatch):
    """Ten attempts a minute per address, whichever accounts are tried; a forged X-Forwarded-For doesn't help."""
    from app.config import settings
    from app.core.rate_limit import window
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    window.reset()
    try:
        codes = [client.post("/api/auth/login", json={"email": f"guess{i}@lexora-demo.in", "password": "Nope12345"}).status_code
                 for i in range(10)]
        assert set(codes) == {401}
        blocked = client.post("/api/auth/login", json={"email": "guess99@lexora-demo.in", "password": "Nope12345"},
                              headers={"X-Forwarded-For": "203.0.113.9"})
        assert blocked.status_code == 429 and blocked.json()["code"] == "rate_limited"
        assert int(blocked.headers["Retry-After"]) > 0
        # other endpoints are not affected
        assert client.get("/api/health").status_code == 200
    finally:
        window.reset()


def test_sliding_window_frees_up_after_the_window():
    from app.core.rate_limit import SlidingWindow
    w = SlidingWindow()
    key = ("login", "198.51.100.7")
    assert all(w.hit(key, 3, 60, now=t) == 0 for t in (0, 1, 2))
    assert w.hit(key, 3, 60, now=3) == 57          # seconds until the oldest attempt expires
    assert w.hit(key, 3, 60, now=61) == 0           # oldest attempt has left the window
