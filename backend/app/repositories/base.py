"""
app/repositories/base.py
Generic CRUD repository. Services talk to repositories, repositories talk to SQLAlchemy -
so no SQL is scattered through the API layer, and every list is paginated and sortable
through a whitelist (no user-controlled column names reach the database).
"""
from dataclasses import dataclass
from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import Conflict, NotFound
from app.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)
MAX_PAGE_SIZE = 200


@dataclass
class Page(Generic[ModelT]):
    items: Sequence[Any]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.page_size))


class Repository(Generic[ModelT]):
    model: type[ModelT]
    label = "Record"
    sortable: dict[str, Any] = {}          # public sort key -> column
    default_sort = "-id"

    def __init__(self, db: Session):
        self.db = db

    # ── read ──
    def get(self, id_: Any) -> ModelT | None:
        return self.db.get(self.model, id_)

    def get_or_404(self, id_: Any) -> ModelT:
        obj = self.get(id_)
        if obj is None:
            raise NotFound(f"{self.label} {id_} does not exist.")
        return obj

    def select(self) -> Select:
        return select(self.model)

    def all(self, stmt: Select | None = None) -> Sequence[ModelT]:
        return self.db.scalars(stmt if stmt is not None else self.select()).unique().all()

    def first(self, stmt: Select) -> ModelT | None:
        return self.db.scalars(stmt.limit(1)).unique().first()

    def count(self, stmt: Select) -> int:
        return self.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0

    def apply_sort(self, stmt: Select, sort: str | None) -> Select:
        key = sort or self.default_sort
        desc = key.startswith("-")
        col = self.sortable.get(key.lstrip("-")) or getattr(self.model, "id")
        return stmt.order_by(col.desc() if desc else col.asc(), getattr(self.model, "id").desc())

    def paginate(self, stmt: Select, page: int = 1, page_size: int = 25, sort: str | None = None) -> Page:
        page = max(1, page)
        page_size = max(1, min(page_size, MAX_PAGE_SIZE))
        total = self.count(stmt)
        rows = self.db.scalars(self.apply_sort(stmt, sort).offset((page - 1) * page_size).limit(page_size)).unique().all()
        return Page(rows, total, page, page_size)

    # ── write ──
    def add(self, obj: ModelT) -> ModelT:
        self.db.add(obj)
        self.db.flush()                     # assigns the primary key, surfaces constraint errors early
        return obj

    def create(self, **values) -> ModelT:
        return self.add(self.model(**values))

    def update(self, obj: ModelT, **values) -> ModelT:
        for k, v in values.items():
            setattr(obj, k, v)
        self.db.flush()
        return obj

    def delete(self, obj: ModelT):
        self.db.delete(obj)
        self.db.flush()

    def commit(self):
        """Commit the unit of work; turn database conflicts into clear API errors."""
        try:
            self.db.commit()
        except IntegrityError as e:
            self.db.rollback()
            raise Conflict("This change conflicts with existing data.", "integrity_error") from e
        except StaleDataError as e:
            self.db.rollback()
            raise Conflict("Someone else changed this record a moment ago. Reload and try again.", "stale_record") from e
