"""Sessions, login history and password-reset tokens."""
from datetime import datetime, timedelta

from sqlalchemy import or_, select, update

from app.database.base import utcnow
from app.database.models import LoginHistory, PasswordResetToken, User, UserSession
from app.repositories.base import Repository


class SessionRepository(Repository[UserSession]):
    model = UserSession
    label = "Session"

    def by_token_hash(self, token_hash: str) -> UserSession | None:
        return self.first(select(UserSession).where(UserSession.refresh_token_hash == token_hash))

    def active_for_user(self, user_id: int):
        return self.all(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
                                                  UserSession.expires_at > utcnow())
                        .order_by(UserSession.last_used_at.desc()))

    def all_active(self, limit: int = 500):
        return self.all(select(UserSession).where(UserSession.revoked_at.is_(None), UserSession.expires_at > utcnow())
                        .order_by(UserSession.last_used_at.desc()).limit(limit))

    def revoke(self, s: UserSession, reason: str):
        if s.revoked_at is None:
            s.revoked_at, s.revoked_reason = utcnow(), reason
            self.db.flush()

    def revoke_all_for_user(self, user_id: int, reason: str, except_id: int | None = None) -> int:
        stmt = (update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
                .values(revoked_at=utcnow(), revoked_reason=reason))
        if except_id:
            stmt = stmt.where(UserSession.id != except_id)
        return self.db.execute(stmt).rowcount or 0


class LoginHistoryRepository(Repository[LoginHistory]):
    model = LoginHistory
    label = "Sign-in"
    sortable = {"created_at": LoginHistory.created_at, "email": LoginHistory.email, "success": LoginHistory.success}
    default_sort = "-created_at"

    def recent_for_user(self, user_id: int, limit: int = 50):
        return self.all(select(LoginHistory).where(LoginHistory.user_id == user_id)
                        .order_by(LoginHistory.id.desc()).limit(limit))

    def search(self, user_id: int | None = None, success: bool | None = None, portal: str | None = None,
               q: str | None = None, since: datetime | None = None):
        stmt = select(LoginHistory)
        if user_id:
            stmt = stmt.where(LoginHistory.user_id == user_id)
        if success is not None:
            stmt = stmt.where(LoginHistory.success.is_(success))
        if portal:
            stmt = stmt.where(LoginHistory.portal == portal)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.outerjoin(User, LoginHistory.user_id == User.id).where(
                or_(LoginHistory.email.ilike(like), User.name.ilike(like), LoginHistory.ip_address.ilike(like)))
        if since:
            stmt = stmt.where(LoginHistory.created_at >= since)
        return stmt

    def since(self, when: datetime):
        return self.all(select(LoginHistory).where(LoginHistory.created_at >= when))


class ResetTokenRepository(Repository[PasswordResetToken]):
    model = PasswordResetToken
    label = "Reset link"

    def by_hash(self, token_hash: str) -> PasswordResetToken | None:
        return self.first(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash))

    def recent_count(self, user_id: int, minutes: int = 15) -> int:
        return self.count(select(PasswordResetToken).where(PasswordResetToken.user_id == user_id,
                                                           PasswordResetToken.created_at >= utcnow() - timedelta(minutes=minutes)))

    def close_open(self, user_id: int):
        self.db.execute(update(PasswordResetToken)
                        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
                        .values(used_at=utcnow()))
