"""Audit log, notifications, chat history and application settings."""
from datetime import datetime

from sqlalchemy import or_, select, update

from app.database.models import AppSetting, AuditLog, ChatMessage, Notification, User
from app.repositories.base import Repository

AUDIT_CATEGORIES = {"auth": "auth.", "documents": "document.", "workflow": "workflow.", "review": "review.",
                    "users": "user.", "security": "access.", "chatbot": "chatbot.", "settings": "settings.",
                    "rules": "rules.", "model": "model.", "training": "training."}


class AuditRepository(Repository[AuditLog]):
    model = AuditLog
    label = "Activity entry"
    sortable = {"timestamp": AuditLog.timestamp, "action": AuditLog.action}
    default_sort = "-timestamp"

    def record(self, user_id: int | None, action: str, entity_type: str | None = None, entity_id: int | None = None,
               details: str | None = None, ip: str | None = None, user_agent: str | None = None,
               request_id: str | None = None) -> AuditLog:
        row = AuditLog(user_id=user_id, action=action[:80], entity_type=entity_type, entity_id=entity_id,
                       details=(details or None) and details[:2000], ip_address=ip,
                       user_agent=(user_agent or "")[:255] or None, request_id=request_id)
        self.db.add(row)
        return row

    def search(self, user_id: int | None = None, category: str | None = None, q: str | None = None,
               since: datetime | None = None, entity_type: str | None = None, entity_id: int | None = None):
        stmt = select(AuditLog)
        if user_id:
            stmt = stmt.where(AuditLog.user_id == user_id)
        if category in AUDIT_CATEGORIES:
            stmt = stmt.where(AuditLog.action.startswith(AUDIT_CATEGORIES[category]))
        if entity_type:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if entity_id:
            stmt = stmt.where(AuditLog.entity_id == entity_id)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.outerjoin(User, AuditLog.user_id == User.id).where(
                or_(AuditLog.action.ilike(like), AuditLog.details.ilike(like), User.name.ilike(like),
                    AuditLog.ip_address.ilike(like)))
        if since:
            stmt = stmt.where(AuditLog.timestamp >= since)
        return stmt

    def last(self, user_id: int | None, action: str, entity_id: int | None) -> AuditLog | None:
        return self.first(select(AuditLog).where(AuditLog.user_id == user_id, AuditLog.action == action,
                                                 AuditLog.entity_id == entity_id).order_by(AuditLog.id.desc()))


class NotificationRepository(Repository[Notification]):
    model = Notification
    label = "Notification"

    def for_user(self, user_id: int, unread_only=False, limit=50):
        stmt = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        return self.all(stmt.order_by(Notification.id.desc()).limit(limit))

    def mark_all_read(self, user_id: int):
        self.db.execute(update(Notification).where(Notification.user_id == user_id, Notification.is_read.is_(False))
                        .values(is_read=True))

    def unread_count(self, user_id: int) -> int:
        return self.count(select(Notification).where(Notification.user_id == user_id, Notification.is_read.is_(False)))


class ChatRepository(Repository[ChatMessage]):
    model = ChatMessage
    label = "Chat message"

    def history(self, user_id: int, limit: int = 30):
        rows = self.all(select(ChatMessage).where(ChatMessage.user_id == user_id).order_by(ChatMessage.id.desc()).limit(limit))
        return list(reversed(rows))


class SettingsRepository(Repository[AppSetting]):
    model = AppSetting
    label = "Setting"

    def as_dict(self) -> dict:
        return {s.key: s.value.get("value") for s in self.all()}

    def upsert(self, key: str, value, user_id: int | None) -> AppSetting:
        row = self.get(key)
        if row is None:
            return self.add(AppSetting(key=key, value={"value": value}, updated_by_id=user_id))
        if row.value.get("value") != value:
            row.value = {"value": value}
            row.updated_by_id = user_id
            self.db.flush()
        return row
