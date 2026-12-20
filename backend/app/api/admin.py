"""
app/api/admin.py
Administration: users, departments and the approval / security policy.
  /api/users/*        list (filters, paging), create, update, activate, set password, sessions
  /api/departments/*  CRUD (delete only when no user belongs to it)
  /api/settings/*     read policy (everyone), update / reset policy (admins, validated, audited),
                      approval rules (amount bands, partner, department, document type), settings history
"""
from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import RequestMeta, get_current_user, request_meta, require_admin
from app.core.errors import Forbidden, ValidationFailed
from app.database.connection import get_db
from app.database.models import Department, Role, User
from app.database.schemas import (AdminCreateUserIn, AdminSetPasswordIn, DepartmentIn, DepartmentOut, SessionOut,
                                  UserOut, UserStatusIn, UserUpdateIn, page_out)
from app.repositories.security import SessionRepository
from app.repositories.users import DepartmentRepository, UserRepository
from app.services import auth_service
from app.services.auth_service import audit
from app.services import rules_service
from app.services.policy import Policy, load_policy, reset_policy, save_policy

users_router = APIRouter(prefix="/api/users", tags=["users"])
departments_router = APIRouter(prefix="/api/departments", tags=["departments"])
settings_router = APIRouter(prefix="/api/settings", tags=["settings"])


# ── users ────────────────────────────────────────────────────────────────────
@users_router.get("")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db), q: str | None = Query(None, max_length=100),
               role: str | None = None, active: bool | None = None, department_id: int | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), sort: str | None = None):
    repo = UserRepository(db)
    return page_out(repo.paginate(repo.search(q, role, active, department_id), page, page_size, sort), UserOut)


@users_router.post("", response_model=UserOut, status_code=201)
def create_user(body: AdminCreateUserIn, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                db: Session = Depends(get_db)):
    if body.role == Role.SENIOR_ADMIN and admin.role != Role.SENIOR_ADMIN:
        raise Forbidden("Only a senior administrator can create another senior administrator.", "senior_only")
    u = auth_service.create_user(db, name=body.name, email=body.email, password=body.password, role=body.role,
                                 department=body.department, department_id=body.department_id, created_by=admin.id,
                                 ip=meta.ip)
    db.commit()
    return u


@users_router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return UserRepository(db).get_or_404(user_id)


@users_router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdateIn, admin: User = Depends(require_admin),
                meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    u = UserRepository(db).get_or_404(user_id)
    auth_service.update_user(db, admin, u, name=body.name, role=body.role, department_id=body.department_id, ip=meta.ip)
    db.commit()
    return u


@users_router.patch("/{user_id}/status", response_model=UserOut)
def set_status(user_id: int, body: UserStatusIn, admin: User = Depends(require_admin),
               meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    u = UserRepository(db).get_or_404(user_id)
    auth_service.set_active(db, admin, u, body.is_active, meta.ip)
    db.commit()
    return u


@users_router.post("/{user_id}/reset-password", status_code=204)
def set_password(user_id: int, body: AdminSetPasswordIn, admin: User = Depends(require_admin),
                 meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    auth_service.admin_set_password(db, admin, UserRepository(db).get_or_404(user_id), body.new_password, meta.ip)
    db.commit()


@users_router.get("/{user_id}/sessions", response_model=list[SessionOut])
def user_sessions(user_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    UserRepository(db).get_or_404(user_id)
    return SessionRepository(db).active_for_user(user_id)


# ── departments ──────────────────────────────────────────────────────────────
def _department_out(dep: Department, users: int) -> DepartmentOut:
    # Department.users is the relationship (a list); the API returns the head-count instead.
    return DepartmentOut(id=dep.id, name=dep.name, description=dep.description, users=users, created_at=dep.created_at)


@departments_router.get("", response_model=list[DepartmentOut])
def list_departments(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [_department_out(dep, n) for dep, n in DepartmentRepository(db).with_counts()]


@departments_router.post("", response_model=DepartmentOut, status_code=201)
def create_department(body: DepartmentIn, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                      db: Session = Depends(get_db)):
    repo = DepartmentRepository(db)
    if repo.by_name(body.name):
        raise ValidationFailed(f"A department called {body.name} already exists.", "duplicate")
    dep = repo.create(name=body.name, description=body.description)
    audit(db, admin.id, "settings.department_create", "department", dep.id, dep.name, meta.ip)
    db.commit()
    return _department_out(dep, 0)


@departments_router.patch("/{department_id}", response_model=DepartmentOut)
def update_department(department_id: int, body: DepartmentIn, admin: User = Depends(require_admin),
                      meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    repo = DepartmentRepository(db)
    dep = repo.get_or_404(department_id)
    other = repo.by_name(body.name)
    if other and other.id != dep.id:
        raise ValidationFailed(f"A department called {body.name} already exists.", "duplicate")
    repo.update(dep, name=body.name, description=body.description)
    audit(db, admin.id, "settings.department_update", "department", dep.id, dep.name, meta.ip)
    db.commit()
    return _department_out(dep, repo.user_count(dep))


@departments_router.delete("/{department_id}", status_code=204)
def delete_department(department_id: int, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                      db: Session = Depends(get_db)):
    repo = DepartmentRepository(db)
    dep = repo.get_or_404(department_id)
    repo.delete_if_unused(dep)
    audit(db, admin.id, "settings.department_delete", "department", department_id, dep.name, meta.ip)
    db.commit()


# ── policy ───────────────────────────────────────────────────────────────────
@settings_router.get("/policy")
def get_policy_settings(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = load_policy(db)
    return {"values": p.model_dump(), "schema": {k: {"description": f.description, "default": f.default}
                                                 for k, f in Policy.model_fields.items()}}


@settings_router.put("/policy")
def update_policy(changes: dict, admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                  db: Session = Depends(get_db)):
    unknown = set(changes) - set(Policy.model_fields)
    if unknown:
        raise ValidationFailed(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    current = load_policy(db)
    try:
        preview = Policy(**{**current.model_dump(), **changes})
    except ValueError as e:
        raise ValidationFailed(str(e).replace("Value error, ", "").split("\n[type=")[0])
    # never require an approval level that nobody holds (checked before anything is saved)
    if preview.default_review_role != current.default_review_role:
        rules_service.check_level(db, preview.default_review_role)
    if preview.amount_tiers_enabled and not current.amount_tiers_enabled:
        for t in rules_service.list_rules(db)["tiers"]:
            if t["enabled"] and not t["auto_approve"]:
                rules_service.check_level(db, t["required_role"])
    p, diff = save_policy(db, changes, admin.id)
    if diff:
        audit(db, admin.id, "settings.policy_update", "settings", None,
              "; ".join(f"{k}: {a} -> {b}" for k, (a, b) in diff.items()), meta.ip)
    db.commit()
    return {"values": p.model_dump(), "changed": list(diff)}


@settings_router.post("/policy/reset")
def reset_policy_settings(admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                          db: Session = Depends(get_db)):
    p, diff = reset_policy(db, admin.id)
    audit(db, admin.id, "settings.policy_reset", "settings", None,
          "; ".join(f"{k}: {a} -> {b}" for k, (a, b) in diff.items()) or "already at defaults", meta.ip)
    db.commit()
    return {"values": p.model_dump(), "changed": list(diff)}


# ── approval rules ───────────────────────────────────────────────────────────
KIND = "^(tiers|partners|departments|doctypes)$"


@settings_router.get("/rules")
def list_rules(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    """All approval rules (enabled and disabled) and how many people can approve at each level."""
    out = rules_service.list_rules(db)
    out["approvers"] = {lvl: rules_service.holders(db, lvl) for lvl in ("manager", "admin", "senior_admin")}
    return out


@settings_router.post("/rules/reset")
def reset_rules(admin: User = Depends(require_admin), meta: RequestMeta = Depends(request_meta),
                db: Session = Depends(get_db)):
    return rules_service.reset_defaults(db, admin, meta.ip)


@settings_router.post("/rules/{kind}", status_code=201)
def create_rule(body: dict, kind: str = Path(..., pattern=KIND), admin: User = Depends(require_admin),
                meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    return rules_service.create(db, kind, body, admin, meta.ip)


@settings_router.patch("/rules/{kind}/{rule_id}")
def update_rule(body: dict, rule_id: int, kind: str = Path(..., pattern=KIND), admin: User = Depends(require_admin),
                meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    return rules_service.update(db, kind, rule_id, body, admin, meta.ip)


@settings_router.delete("/rules/{kind}/{rule_id}", status_code=204)
def delete_rule(rule_id: int, kind: str = Path(..., pattern=KIND), admin: User = Depends(require_admin),
                meta: RequestMeta = Depends(request_meta), db: Session = Depends(get_db)):
    rules_service.remove(db, kind, rule_id, admin, meta.ip)


@settings_router.get("/history")
def settings_history(limit: int = Query(100, ge=1, le=500), _: User = Depends(require_admin),
                     db: Session = Depends(get_db)):
    """Every change to the policy and the approval rules: who, when, and each value as "old -> new"."""
    from sqlalchemy import or_, select
    from app.database.models import AuditLog
    rows = db.scalars(select(AuditLog).where(or_(AuditLog.action.startswith("settings.policy"),
                                                 AuditLog.action.startswith("rules.")))
                      .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(limit)).all()
    names = {u.id: u.name for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))}
    return [{"id": r.id, "timestamp": r.timestamp, "action": r.action, "admin": names.get(r.user_id),
             "entity_id": r.entity_id,
             "changes": [{"field": c.split(": ", 1)[0], "old": c.split(": ", 1)[1].split(" -> ", 1)[0],
                          "new": c.split(" -> ", 1)[1]} for c in (r.details or "").split("; ")
                         if ": " in c and " -> " in c]}
            for r in rows]
