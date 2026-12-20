"""
app/api/auth.py
/api/auth/*  sign-in (admin / employee pages), token refresh, sign-out, account, password reset,
             own sessions, sign-in history.

Tokens: a 15-minute access token is returned in the body and kept in memory by the browser;
a rotating refresh token lives in an httpOnly cookie (JavaScript can't read it) and is stored
only as a SHA-256 hash in user_sessions. Cookie routes require the X-Lexora-Client header (CSRF).
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import Principal, RequestMeta, get_current_user, get_principal, request_meta, require_admin
from app.config import settings
from app.core.errors import Forbidden, Unauthorized
from app.database.base import utcnow
from app.database.connection import get_db
from app.database.models import Role, User, is_admin
from app.database.schemas import (ForgotPasswordIn, LoginHistoryOut, LoginIn, PasswordChangeIn, RegisterIn,
                                  ResetPasswordIn, SessionOut, TokenOut, UserOut, page_out)
from app.repositories.security import LoginHistoryRepository, SessionRepository
from app.repositories.users import UserRepository
from app.services import auth_service
from app.services.policy import get_policy
from app.utils.security import CLIENT_HEADER, REFRESH_COOKIE, clear_refresh_cookie, set_refresh_cookie

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _require_client_header(request: Request):
    if request.headers.get(CLIENT_HEADER) != "web":
        raise Forbidden("Missing client header.", "csrf")


def _token_out(response: Response, user: User, refresh: str, access: str) -> TokenOut:
    set_refresh_cookie(response, refresh)
    return TokenOut(access_token=access, expires_in=settings.access_token_minutes * 60, user=UserOut.model_validate(user))


@router.get("/options")
def sign_in_options():
    """Public: what the sign-in page may offer (no secrets)."""
    return {"allow_self_registration": get_policy().allow_self_registration, "app_name": settings.app_name}


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, response: Response, meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    user, row = auth_service.authenticate(db, body.email, body.password, body.portal, meta.ip, meta.user_agent)
    _, refresh, access = auth_service.open_session(db, user, row, meta.ip, meta.user_agent)
    db.commit()
    return _token_out(response, user, refresh, access)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, response: Response, meta: RequestMeta = Depends(request_meta),
             db: Session = Depends(get_db)):
    if not get_policy().allow_self_registration:
        raise Forbidden("Self-registration is turned off. Ask an administrator for an account.", "registration_closed")
    auth_service.create_user(db, name=body.name, email=body.email, password=body.password, role=Role.EMPLOYEE,
                             department=body.department, ip=meta.ip)
    db.commit()
    user, row = auth_service.authenticate(db, body.email, body.password, "employee", meta.ip, meta.user_agent)
    _, refresh, access = auth_service.open_session(db, user, row, meta.ip, meta.user_agent)
    db.commit()
    return _token_out(response, user, refresh, access)


@router.post("/refresh", response_model=None, dependencies=[Depends(_require_client_header)])
def refresh(request: Request, response: Response, meta: RequestMeta = Depends(request_meta),
            db: Session = Depends(get_db)):
    try:
        user, new_refresh, access = auth_service.refresh_session(db, request.cookies.get(REFRESH_COOKIE),
                                                                 meta.ip, meta.user_agent)
    except Unauthorized as e:                      # forget a dead cookie so the browser stops sending it
        out = JSONResponse(status_code=401, content={"detail": e.message, "code": e.code})
        clear_refresh_cookie(out)
        return out
    db.commit()
    return _token_out(response, user, new_refresh, access)


@router.post("/logout", status_code=204, dependencies=[Depends(_require_client_header)])
def logout(response: Response, p: Principal = Depends(get_principal), meta: RequestMeta = Depends(request_meta),
           db: Session = Depends(get_db)):
    auth_service.logout(db, p.user, p.session_id, meta.ip)
    db.commit()
    clear_refresh_cookie(response)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/change-password", status_code=204)
def change_password(body: PasswordChangeIn, p: Principal = Depends(get_principal),
                    meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    auth_service.change_password(db, p.user, body.current_password, body.new_password, p.session_id, meta.ip)
    db.commit()


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordIn, portal: str = "employee", meta: RequestMeta = Depends(request_meta),
                    db: Session = Depends(get_db)):
    """Same answer whether or not the account exists, so emails can't be discovered."""
    link = auth_service.request_password_reset(db, body.email, "admin" if portal == "admin" else "employee", meta.ip)
    db.commit()
    out = {"message": f"If an account exists for that email, a reset link has been sent. It works once and expires "
                      f"in {get_policy().reset_token_minutes} minutes."}
    if link:
        out["dev_reset_link"] = link
    return out


@router.post("/reset-password")
def reset_password(body: ResetPasswordIn, meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    user = auth_service.reset_password(db, body.token, body.new_password, meta.ip)
    db.commit()
    return {"message": "Your password has been changed. Sign in with the new password.", "role": user.role}


# ── sessions ─────────────────────────────────────────────────────────────────
@router.get("/sessions", response_model=list[SessionOut])
def my_sessions(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    out = []
    for s in SessionRepository(db).active_for_user(p.user.id):
        o = SessionOut.model_validate(s)
        o.current = s.id == p.session_id
        out.append(o)
    return out


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(session_id: int, p: Principal = Depends(get_principal), meta: RequestMeta = Depends(request_meta),
                   db: Session = Depends(get_db)):
    auth_service.revoke_session(db, p.user, session_id, meta.ip)
    db.commit()


# ── sign-in history ──────────────────────────────────────────────────────────
def _history_item(r) -> LoginHistoryOut:
    o = LoginHistoryOut.model_validate(r)
    if r.user is not None:
        o.user_name, o.role = r.user.name, r.user.role
    return o


@router.get("/login-history")
def login_history(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                  user_id: int | None = None, success: bool | None = None, portal: str | None = None,
                  q: str | None = Query(None, max_length=100), days: int | None = Query(None, ge=1, le=365),
                  page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200), sort: str | None = None):
    """Admins see every attempt; employees only their own."""
    repo = LoginHistoryRepository(db)
    uid = user_id if is_admin(user) else user.id
    stmt = repo.search(uid, success, portal, q if is_admin(user) else None,
                       utcnow() - timedelta(days=days) if days else None)
    pg = repo.paginate(stmt, page, page_size, sort)
    return {**page_out(pg, LoginHistoryOut), "items": [_history_item(r) for r in pg.items]}


@router.get("/login-stats")
def login_stats(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    day_rows = LoginHistoryRepository(db).since(utcnow() - timedelta(hours=24))
    users = UserRepository(db)
    locked = [u.email for u in users.all(users.search(active=True)) if auth_service.lock_remaining_minutes(db, u)]
    return {"logins_24h": sum(r.success for r in day_rows), "failed_24h": sum(not r.success for r in day_rows),
            "active_sessions": len(SessionRepository(db).all_active()), "locked_accounts": locked,
            "unique_users_24h": len({r.user_id for r in day_rows if r.success})}
