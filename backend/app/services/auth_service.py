"""
app/services/auth_service.py
Identity: accounts, sign-in with lockout, database-backed sessions with rotating refresh
tokens, sign-out, password change / reset, and the audit trail for all of it.
"""
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
from app.core.logging import request_id_var
from app.database.base import utcnow
from app.database.models import LoginHistory, Role, User, UserSession, is_admin
from app.repositories.activity import AuditRepository
from app.repositories.security import LoginHistoryRepository, ResetTokenRepository, SessionRepository
from app.repositories.users import DepartmentRepository, UserRepository
from app.services.email_service import email_enabled, send_email
from app.services.policy import get_policy
from app.utils.security import create_access_token, hash_password, new_opaque_token, sha256, verify_password

log = logging.getLogger(__name__)
GENERIC_LOGIN_ERROR = "Email or password is incorrect."


def audit(db: Session, user_id: int | None, action: str, entity_type: str | None = None, entity_id: int | None = None,
          details: str | None = None, ip: str | None = None, user_agent: str | None = None):
    AuditRepository(db).record(user_id, action, entity_type, entity_id, details, ip, user_agent, request_id_var.get())


# ── accounts ─────────────────────────────────────────────────────────────────
def create_user(db: Session, *, name: str, email: str, password: str, role: str = Role.EMPLOYEE,
                department: str | None = None, department_id: int | None = None, created_by: int | None = None,
                ip: str | None = None) -> User:
    users = UserRepository(db)
    if users.by_email(email):
        raise Conflict("An account with this email already exists.", "email_taken")
    if role not in Role.ALL:
        raise ValidationFailed("Unknown role.")
    deps = DepartmentRepository(db)
    dep = deps.get(department_id) if department_id else deps.get_or_create(department)
    user = users.create(name=name.strip(), email=email.strip().lower(), password_hash=hash_password(password),
                        role=role, department_id=dep.id if dep else None, password_changed_at=utcnow())
    audit(db, created_by or user.id, "user.create", "user", user.id, f"{user.email} as {role}", ip)
    return user


def update_user(db: Session, actor: User, user: User, *, name: str | None = None, role: str | None = None,
                department_id: int | None = 0, ip: str | None = None) -> User:
    changes = []
    if name and name.strip() != user.name:
        user.name = name.strip()
        changes.append("name")
    if role and role != user.role:
        if user.id == actor.id:
            raise Forbidden("You cannot change your own role.")
        _guard_senior(actor, user, role)
        if user.role in Role.ADMINS and role not in Role.ADMINS and UserRepository(db).count_admins() <= 1:
            raise Conflict("Lexora needs at least one active administrator.", "last_admin")
        user.role = role
        SessionRepository(db).revoke_all_for_user(user.id, "role_changed")
        changes.append(f"role={role}")
    if department_id != 0 and department_id != user.department_id:
        # Assign the relationship, not just the id: the user's department was loaded (joined) with the
        # user, so setting only department_id would leave user.department pointing at the old value.
        user.department = DepartmentRepository(db).get_or_404(department_id) if department_id is not None else None
        changes.append("department")
    if changes:
        db.flush()
        audit(db, actor.id, "user.update", "user", user.id, ", ".join(changes), ip)
    return user


def _guard_senior(actor: User, user: User, new_role: str | None = None):
    """Only a senior administrator may grant the senior role or manage a senior administrator's account,
    so an administrator cannot raise their own (or anyone's) approval level."""
    if actor.role == Role.SENIOR_ADMIN:
        return
    if new_role == Role.SENIOR_ADMIN or user.role == Role.SENIOR_ADMIN:
        raise Forbidden("Only a senior administrator can grant the senior administrator role or change a senior "
                        "administrator's account.", "senior_only")


def set_active(db: Session, actor: User, user: User, active: bool, ip=None):
    if user.id == actor.id and not active:
        raise Forbidden("You cannot deactivate your own account.")
    _guard_senior(actor, user)
    if not active and user.role in Role.ADMINS and UserRepository(db).count_admins() <= 1:
        raise Conflict("Lexora needs at least one active administrator.", "last_admin")
    user.is_active = active
    if not active:
        SessionRepository(db).revoke_all_for_user(user.id, "deactivated")
    audit(db, actor.id, "user.activate" if active else "user.deactivate", "user", user.id, user.email, ip)


# ── sign-in ──────────────────────────────────────────────────────────────────
def _recent_failures(db: Session, user: User) -> list[LoginHistory]:
    """Consecutive wrong passwords inside the lockout window, since the last success / password change."""
    p = get_policy()
    since = utcnow() - timedelta(minutes=p.lockout_minutes)
    fails = []
    for r in LoginHistoryRepository(db).recent_for_user(user.id, 50):           # newest first
        if r.success or r.created_at < since:
            break
        if user.password_changed_at and r.created_at < user.password_changed_at:
            break
        if r.reason == "wrong_password":
            fails.append(r)
    return fails


def lock_remaining_minutes(db: Session, user: User) -> int:
    p = get_policy()
    fails = _recent_failures(db, user)
    if len(fails) < p.max_failed_logins:
        return 0
    left = p.lockout_minutes - (utcnow() - fails[0].created_at).total_seconds() / 60
    return max(1, int(left + 0.999))


def authenticate(db: Session, email: str, password: str, portal: str | None, ip: str | None, ua: str | None
                 ) -> tuple[User, LoginHistory]:
    """Verify credentials (and the sign-in page when one is given). Every attempt is stored in login_history.

    portal=None is the unified sign-in: any active user may sign in and is sent to their own role's dashboard.
    """
    user = UserRepository(db).by_email(email)
    history = LoginHistoryRepository(db)
    strict_portal = portal is not None
    if portal is None:
        portal = "admin" if user is not None and user.role != Role.EMPLOYEE else "employee"

    def record(success: bool, reason: str | None) -> LoginHistory:
        return history.create(user_id=user.id if user else None, email=email.strip().lower()[:180], portal=portal,
                              success=success, reason=reason, ip_address=ip, user_agent=ua)

    def fail(reason: str, message: str):
        record(False, reason)
        audit(db, user.id if user else None, "auth.login_failed", "user", user.id if user else None,
              f"{email} on {portal} page: {reason}", ip, ua)
        db.commit()                         # the failed attempt must be stored even though we raise
        raise Unauthorized(message, reason)

    if user is None:
        fail("unknown_email", GENERIC_LOGIN_ERROR)
    minutes = lock_remaining_minutes(db, user)
    if minutes:
        fail("locked", f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes > 1 else ''}, "
                       "or reset your password.")
    if not verify_password(password, user.password_hash):
        left = get_policy().max_failed_logins - len(_recent_failures(db, user)) - 1
        msg = GENERIC_LOGIN_ERROR
        if left <= 0:
            msg = f"Too many wrong passwords. Your account is locked for {get_policy().lockout_minutes} minutes."
        elif left <= 2:
            msg = f"{GENERIC_LOGIN_ERROR} {left} attempt{'s' if left > 1 else ''} left before the account is locked."
        fail("wrong_password", msg)
    if not user.is_active:
        fail("inactive", "This account has been deactivated. Contact your administrator.")
    if strict_portal and portal == "admin" and user.role == Role.EMPLOYEE:
        fail("wrong_portal", "This sign-in page is for administrators. Employees sign in on the employee page.")
    if strict_portal and portal == "employee" and user.role in Role.ADMINS:
        fail("wrong_portal", "Administrators sign in on the administrator page.")
    row = record(True, None)
    user.last_login_at = utcnow()
    audit(db, user.id, "auth.login", "user", user.id, f"{portal} page", ip, ua)
    return user, row


def open_session(db: Session, user: User, login: LoginHistory | None, ip, ua) -> tuple[UserSession, str, str]:
    """Create a session row; returns (session, refresh_token, access_token). Caller commits."""
    refresh = new_opaque_token()
    s = SessionRepository(db).create(user_id=user.id, login_id=login.id if login else None,
                                     refresh_token_hash=sha256(refresh), ip_address=ip, user_agent=ua,
                                     expires_at=utcnow() + timedelta(days=settings.refresh_token_days))
    return s, refresh, create_access_token(user.id, user.role, s.id)


def refresh_session(db: Session, refresh_token: str | None, ip, ua) -> tuple[User, str, str]:
    """Rotate the refresh token (old one stops working) and issue a new access token."""
    if not refresh_token:
        raise Unauthorized("Not signed in.", "no_session")
    sessions = SessionRepository(db)
    s = sessions.by_token_hash(sha256(refresh_token))
    if s is None or not s.is_active or not s.user.is_active:
        raise Unauthorized("Your session has ended. Sign in again.", "session_expired")
    new_refresh = new_opaque_token()
    s.refresh_token_hash = sha256(new_refresh)
    s.last_used_at, s.ip_address, s.user_agent = utcnow(), ip or s.ip_address, ua or s.user_agent
    db.flush()
    return s.user, new_refresh, create_access_token(s.user.id, s.user.role, s.id)


def session_is_valid(db: Session, session_id: int | None, user_id: int) -> bool:
    if not session_id:
        return False
    s = SessionRepository(db).get(session_id)
    return bool(s and s.user_id == user_id and s.is_active)


def logout(db: Session, user: User, session_id: int | None, ip=None):
    sessions = SessionRepository(db)
    s = sessions.get(session_id) if session_id else None
    if s and s.user_id == user.id:
        sessions.revoke(s, "signed_out")
        if s.login_id:
            login = LoginHistoryRepository(db).get(s.login_id)
            if login and login.logout_at is None:
                login.logout_at = utcnow()
    audit(db, user.id, "auth.logout", "user", user.id, ip=ip)


def revoke_session(db: Session, actor: User, session_id: int, ip=None):
    s = SessionRepository(db).get_or_404(session_id)
    if s.user_id != actor.id and not is_admin(actor):
        raise NotFound(f"Session {session_id} does not exist.")
    SessionRepository(db).revoke(s, "revoked_by_admin" if s.user_id != actor.id else "revoked_by_user")
    audit(db, actor.id, "auth.session_revoked", "user", s.user_id, f"session {s.id}", ip)


# ── passwords ────────────────────────────────────────────────────────────────
def _set_password(db: Session, user: User, new: str, revoke_reason: str, keep_session: int | None = None):
    user.password_hash = hash_password(new)
    user.password_changed_at = utcnow()
    ResetTokenRepository(db).close_open(user.id)
    SessionRepository(db).revoke_all_for_user(user.id, revoke_reason, except_id=keep_session)


def change_password(db: Session, user: User, current: str, new: str, session_id: int | None, ip=None):
    if not verify_password(current, user.password_hash):
        audit(db, user.id, "auth.password_change_failed", "user", user.id, ip=ip)
        db.commit()
        raise ValidationFailed("Current password is incorrect.", "wrong_password")
    if verify_password(new, user.password_hash):
        raise ValidationFailed("The new password must be different from the current one.")
    _set_password(db, user, new, "password_changed", keep_session=session_id)   # other devices are signed out
    audit(db, user.id, "auth.password_change", "user", user.id, ip=ip)


def admin_set_password(db: Session, admin: User, user: User, new: str, ip=None):
    _guard_senior(admin, user)
    _set_password(db, user, new, "password_reset_by_admin")
    audit(db, admin.id, "user.password_reset_by_admin", "user", user.id, user.email, ip)


def request_password_reset(db: Session, email: str, portal: str, ip=None) -> str | None:
    """Create a single-use link and e-mail it. Returns the link only in development without SMTP."""
    p = get_policy()
    user = UserRepository(db).by_email(email)
    if user is None or not user.is_active:
        audit(db, None, "auth.password_reset_requested", details=f"{email} (no active account)", ip=ip)
        return None
    tokens = ResetTokenRepository(db)
    if tokens.recent_count(user.id) >= 3:
        audit(db, user.id, "auth.password_reset_throttled", "user", user.id, ip=ip)
        return None
    token = new_opaque_token()
    tokens.create(user_id=user.id, token_hash=sha256(token), requested_ip=ip,
                  expires_at=utcnow() + timedelta(minutes=p.reset_token_minutes))
    audit(db, user.id, "auth.password_reset_requested", "user", user.id, ip=ip)
    db.commit()
    base = settings.frontend_url.rstrip("/")
    link = f"{base}/reset-password?token={token}&portal={portal}"
    body = (f"Hello {user.name},\n\nSomeone asked to reset the password for your Lexora account.\n"
            f"Open this link within {p.reset_token_minutes} minutes to choose a new password:\n\n{link}\n\n"
            "If it wasn't you, ignore this e-mail; your password stays the same.\n")
    if send_email(user.email, "Reset your Lexora password", body):
        return None
    if settings.environment == "development":
        log.warning("E-mail not sent (no provider configured or delivery failed) - reset link for %s: %s", user.email, link)
    else:   # a working reset link in a production log would let anyone who reads the log take over the account
        log.warning("E-mail not sent (no provider configured or delivery failed) - reset requested for %s", user.email)
    return link if settings.environment == "development" and not email_enabled() else None


def reset_password(db: Session, token: str, new_password: str, ip=None) -> User:
    row = ResetTokenRepository(db).by_hash(sha256(token))
    if row is None or row.used_at is not None:
        raise ValidationFailed("This reset link is invalid or has already been used. Ask for a new one.", "token_invalid")
    if row.expires_at < utcnow():
        raise ValidationFailed("This reset link has expired. Ask for a new one.", "token_expired")
    user = UserRepository(db).get_or_404(row.user_id)
    _set_password(db, user, new_password, "password_reset")
    audit(db, user.id, "auth.password_reset", "user", user.id, ip=ip)
    return user


def console_reset_password(db: Session, email: str, new: str) -> User:
    """Server-console recovery (python -m app.cli reset-password). Whoever can run this already controls the
    server and its database, so no old password is asked for. The new password is hashed, every session of
    the account is signed out, and the change is written to the audit log. Unknown emails are refused."""
    user = UserRepository(db).by_email(email.strip().lower())
    if user is None:
        raise NotFound("No account has this email.", "user_not_found")
    _set_password(db, user, new, "password_reset_console")
    audit(db, None, "auth.password_reset_console", "user", user.id, user.email)
    return user


def bootstrap_admin(db: Session) -> User | None:
    """First start only: create the administrator named in BOOTSTRAP_ADMIN_* if there are no users."""
    users = UserRepository(db)
    if users.count(users.select()):
        return None
    if not (settings.bootstrap_admin_email and settings.bootstrap_admin_password):
        log.warning("No users yet. Create the first administrator: python -m app.cli create-admin")
        return None
    u = create_user(db, name=settings.bootstrap_admin_name, email=settings.bootstrap_admin_email,
                    password=settings.bootstrap_admin_password, role=settings.bootstrap_admin_role,
                    department="Administration")
    db.commit()
    log.info("Created the first account %s (%s)", u.email, Role.LABEL[u.role])
    return u
