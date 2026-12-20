"""
app/api/deps.py
Request dependencies: database session, current user (JWT + live session check),
role guard, document permission check and request metadata.
FastAPI enforces these on every request - hiding buttons in React is not security.
"""
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, Unauthorized
from app.database.connection import get_db
from app.database.models import Document, User, is_admin, is_reviewer
from app.services.access import can_view
from app.repositories.documents import DocumentRepository
from app.repositories.users import UserRepository
from app.services.auth_service import session_is_valid
from app.utils.security import client_ip, decode_access_token, user_agent

bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user: User
    session_id: int


@dataclass
class RequestMeta:
    ip: str | None
    user_agent: str | None


def request_meta(request: Request) -> RequestMeta:
    return RequestMeta(client_ip(request), user_agent(request))


def get_principal(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                  db: Session = Depends(get_db)) -> Principal:
    if creds is None:
        raise Unauthorized("Sign in to continue.", "not_authenticated")
    try:
        payload = decode_access_token(creds.credentials)
        user_id, sid = int(payload["sub"]), int(payload["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise Unauthorized("Your session has expired. Sign in again.", "token_invalid")
    user = UserRepository(db).get(user_id)
    if user is None or not user.is_active or not session_is_valid(db, sid, user_id):
        raise Unauthorized("Your session has ended. Sign in again.", "session_ended")
    request.state.user_id = user.id
    return Principal(user, sid)


def get_current_user(p: Principal = Depends(get_principal)) -> User:
    return p.user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise Forbidden("Only administrators can do this.")
    return user


def require_reviewer(user: User = Depends(get_current_user)) -> User:
    if not is_reviewer(user):
        raise Forbidden("Only reviewers (managers and administrators) can do this.")
    return user


def get_permitted_document(document_id: int, db: Session, user: User, include_deleted: bool = False) -> Document:
    """404 if missing (or deleted), 403 if it belongs to someone else - employees only see their own."""
    doc = DocumentRepository(db).get(document_id)
    if doc is None or (doc.deleted_at is not None and not (include_deleted and is_admin(user))):
        raise NotFound(f"Document {document_id} does not exist.")
    if not can_view(user, doc):
        raise Forbidden("You do not have access to this document.")
    return doc
