"""
app/utils/security.py
Password hashing (Argon2id via pwdlib), short-lived JWT access tokens (PyJWT),
opaque refresh tokens (stored only as SHA-256) and request helpers.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.config import settings

_hasher = PasswordHash.recommended()
REFRESH_COOKIE = "lexora_refresh"
CLIENT_HEADER = "x-lexora-client"           # custom header: blocks cross-site form posts (CSRF) on cookie routes


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password, password_hash)
    except Exception:                        # malformed hash -> wrong password
        return False


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(user_id: int, role: str, session_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "role": role, "sid": session_id, "iat": now, "typ": "access",
               "exp": now + timedelta(minutes=settings.access_token_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Raises jwt.PyJWTError if the token is invalid, expired or not an access token."""
    data = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if data.get("typ") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return data


def client_ip(request) -> str | None:
    """Real client IP, also behind a proxy (first X-Forwarded-For entry)."""
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def user_agent(request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:255] if ua else None


def set_refresh_cookie(response, token: str):
    response.set_cookie(REFRESH_COOKIE, token, max_age=settings.refresh_token_days * 86400, httponly=True,
                        secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/api/auth")


def clear_refresh_cookie(response):
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth", secure=settings.cookie_secure,
                           samesite=settings.cookie_samesite, httponly=True)
