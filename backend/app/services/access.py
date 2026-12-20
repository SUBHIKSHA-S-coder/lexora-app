"""
app/services/access.py
Who may see and who may decide which document - one place, used by every endpoint, the chatbot and reports.

  employee      sees own documents
  manager       sees own + documents of people in the same department; reviews escalated documents of that
                department that need the manager level (not their own)
  admin         sees everything; reviews documents that need manager or admin level
  senior_admin  sees everything; reviews every level
An escalated document records the level it needs in documents.required_role (approval rules,
app/agents/routing.py). Documents escalated before migration 0005 have none and count as "admin", as before.
"""
from sqlalchemy import or_, select

from app.database.models import Document, Role, User, is_admin, rank

DEFAULT_LEVEL = Role.ADMIN


def visible_documents(stmt, user: User):
    """Narrow a select(Document ...) to what this user may see."""
    if is_admin(user):
        return stmt
    if user.role == Role.MANAGER and user.department_id:
        team = select(User.id).where(User.department_id == user.department_id)
        return stmt.where(or_(Document.user_id == user.id, Document.user_id.in_(team)))
    return stmt.where(Document.user_id == user.id)


def can_view(user: User, doc: Document) -> bool:
    if is_admin(user) or doc.user_id == user.id:
        return True
    owner = doc.owner
    return (user.role == Role.MANAGER and user.department_id is not None and owner is not None
            and owner.department_id == user.department_id)


def required_level(doc: Document) -> str:
    return doc.required_role or DEFAULT_LEVEL


def review_refusal(user: User, doc: Document) -> str | None:
    """Why this user may not decide this document, or None if they may."""
    if user.role not in Role.REVIEWERS:
        return "Only reviewers (managers and administrators) can decide documents."
    need = required_level(doc)
    if rank(user.role) < rank(need):
        return f"This document needs {Role.LABEL[need].lower()} approval; you are a {Role.LABEL[user.role].lower()}."
    if user.role == Role.MANAGER:
        if doc.user_id == user.id:
            return "Managers cannot approve their own documents."
        if not can_view(user, doc):
            return "Managers can only decide documents from their own department."
    return None
