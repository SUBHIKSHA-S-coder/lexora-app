"""
app/core/roles.py
Roles and approval levels (no database imports, so the approval rules can be tested on their own).
"""


class Role:
    """employee < manager < admin < senior_admin. Admins and senior admins administer the system; managers,
    admins and senior admins review escalated documents, each up to their own level (migration 0005)."""
    EMPLOYEE = "employee"
    MANAGER = "manager"
    ADMIN = "admin"
    SENIOR_ADMIN = "senior_admin"
    ALL = (ADMIN, EMPLOYEE, MANAGER, SENIOR_ADMIN)
    ADMINS = (ADMIN, SENIOR_ADMIN)                          # full administration (settings, users, model)
    REVIEWERS = (MANAGER, ADMIN, SENIOR_ADMIN)              # may decide escalated documents
    RANK = {EMPLOYEE: 0, MANAGER: 1, ADMIN: 2, SENIOR_ADMIN: 3}
    LABEL = {EMPLOYEE: "Employee", MANAGER: "Manager", ADMIN: "Administrator", SENIOR_ADMIN: "Senior administrator"}


REVIEW_LEVELS = Role.REVIEWERS                              # approval levels a rule can require


def rank(role: str | None) -> int:
    return Role.RANK.get(role or "", 0)


def is_admin(user) -> bool:
    return user is not None and user.role in Role.ADMINS


def is_reviewer(user) -> bool:
    return user is not None and user.role in Role.REVIEWERS
