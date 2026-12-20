"""
app/api/notifications.py
/api/notifications/*  a user's own notifications only.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.errors import NotFound
from app.database.connection import get_db
from app.database.models import User
from app.database.schemas import NotificationOut
from app.repositories.activity import NotificationRepository

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("")
def list_notifications(unread_only: bool = False, limit: int = Query(50, ge=1, le=200),
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = NotificationRepository(db)
    return {"items": [NotificationOut.model_validate(n) for n in repo.for_user(user.id, unread_only, limit)],
            "unread": repo.unread_count(user.id)}


@router.post("/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = NotificationRepository(db)
    n = repo.get(notification_id)
    if not n or n.user_id != user.id:
        raise NotFound("Notification not found.")
    repo.update(n, is_read=True)
    db.commit()


@router.post("/read-all", status_code=204)
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    NotificationRepository(db).mark_all_read(user.id)
    db.commit()
