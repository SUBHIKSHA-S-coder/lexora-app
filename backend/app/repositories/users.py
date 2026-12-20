"""Users and departments."""
from sqlalchemy import func, or_, select

from app.core.errors import Conflict
from app.database.models import Department, DocStatus, Document, Role, User
from app.repositories.base import Repository


class UserRepository(Repository[User]):
    model = User
    label = "User"
    sortable = {"name": User.name, "email": User.email, "role": User.role, "created_at": User.created_at,
                "last_login_at": User.last_login_at}
    default_sort = "name"

    def by_email(self, email: str) -> User | None:
        return self.first(select(User).where(User.email == email.strip().lower()))

    def search(self, q: str | None = None, role: str | None = None, active: bool | None = None,
               department_id: int | None = None):
        stmt = select(User)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(User.name.ilike(like), User.email.ilike(like)))
        if role:
            stmt = stmt.where(User.role == role)
        if active is not None:
            stmt = stmt.where(User.is_active.is_(active))
        if department_id:
            stmt = stmt.where(User.department_id == department_id)
        return stmt

    def least_busy_admin(self) -> User | None:
        """Active administrator with the fewest open escalations (simple load balancing)."""
        return self.least_busy_reviewer(Role.ADMIN)

    def least_busy_reviewer(self, level: str = Role.ADMIN, department_id: int | None = None,
                            exclude_user_id: int | None = None) -> User | None:
        """The reviewer for a document needing `level`: among active users allowed to decide it, the lowest
        sufficient role first (a manager-level document goes to a manager of that department if there is one),
        then the fewest open escalations. Managers only count for their own department and never get their
        own documents."""
        load = (select(Document.assigned_reviewer_id.label("uid"), func.count(Document.id).label("n"))
                .where(Document.status == DocStatus.ESCALATED, Document.deleted_at.is_(None))
                .group_by(Document.assigned_reviewer_id).subquery())
        need = Role.RANK.get(level, Role.RANK[Role.ADMIN])
        for role in sorted(Role.REVIEWERS, key=Role.RANK.get):
            if Role.RANK[role] < need:
                continue
            stmt = select(User).outerjoin(load, load.c.uid == User.id).where(User.role == role, User.is_active.is_(True))
            if role == Role.MANAGER:
                if department_id is None:
                    continue
                stmt = stmt.where(User.department_id == department_id)
                if exclude_user_id is not None:
                    stmt = stmt.where(User.id != exclude_user_id)
            found = self.first(stmt.order_by(func.coalesce(load.c.n, 0), User.id))
            if found is not None:
                return found
        return None

    def count_admins(self, active_only=True) -> int:
        stmt = select(User).where(User.role.in_(Role.ADMINS))
        if active_only:
            stmt = stmt.where(User.is_active.is_(True))
        return self.count(stmt)


class DepartmentRepository(Repository[Department]):
    model = Department
    label = "Department"
    sortable = {"name": Department.name, "created_at": Department.created_at}
    default_sort = "name"

    def by_name(self, name: str) -> Department | None:
        return self.first(select(Department).where(func.lower(Department.name) == name.strip().lower()))

    def get_or_create(self, name: str | None) -> Department | None:
        if not name or not name.strip():
            return None
        return self.by_name(name) or self.create(name=name.strip()[:80])

    def with_counts(self):
        n = select(func.count(User.id)).where(User.department_id == Department.id).scalar_subquery()
        return self.db.execute(select(Department, n.label("users")).order_by(Department.name)).all()

    def user_count(self, dep: Department) -> int:
        return self.db.scalar(select(func.count(User.id)).where(User.department_id == dep.id)) or 0

    def delete_if_unused(self, dep: Department):
        if self.user_count(dep):
            raise Conflict(f"{dep.name} still has users. Move them to another department first.", "department_in_use")
        self.delete(dep)
