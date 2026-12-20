"""
app/api/reports.py
/api/reports/*  dashboard summary, filtered export (CSV, Excel or PDF), agent activity, audit (activity) log.
"""
import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.api.documents import _day
from app.database.base import utcnow
from app.database.connection import get_db
from app.database.models import AgentLog, Document, User, WorkflowRun
from app.database.schemas import AuditOut, _as_utc
from app.repositories.activity import AuditRepository
from app.repositories.documents import DocumentRepository
from app.services import report_service

router = APIRouter(prefix="/api/reports", tags=["reports"])
EXPORT_LIMIT = 50000


@router.get("/summary")
def summary(days: int = Query(14, ge=1, le=90), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return report_service.summary(db, user, days=days)


@router.get("/export")
def export_csv(user: User = Depends(get_current_user), db: Session = Depends(get_db),
               status: str | None = None, type: str | None = None, q: str | None = Query(None, max_length=100),
               date_from: date | None = None, date_to: date | None = None,
               format: str = Query("csv", pattern="^(csv|xlsx|pdf)$")):
    """The same filters as the documents list, as CSV (the default), an Excel workbook or a PDF report.
    Everyone gets only the documents they may see (the same search as the documents list)."""
    stmt = DocumentRepository(db).search(user, status=status, doc_type=type, q=q, date_from=_day(date_from),
                                         date_to=_day(date_to, end=True)).order_by(Document.created_at.desc())

    def record(d):
        return [d.id, d.reference or "", d.filename, d.owner_name, d.document_type or "", d.sub_type or "",
                d.status, d.confidence if d.confidence is not None else "", d.risk_score, d.routed_to or "",
                " | ".join(d.decision_reasons), _as_utc(d.created_at), _as_utc(d.updated_at)]

    stamp = f"{utcnow():%Y%m%d_%H%M}"
    if format != "csv":
        from app.services import export_service
        rows = [record(d) for d in db.scalars(stmt.limit(EXPORT_LIMIT)).unique()]
        rows = [[(v.isoformat() if hasattr(v, "isoformat") else v) for v in r] for r in rows]
        if format == "xlsx":
            body, mime = export_service.to_xlsx(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            filters = ", ".join(f"{k}: {v}" for k, v in (("status", status), ("type", type), ("search", q),
                                                            ("from", date_from), ("to", date_to)) if v) or "none"
            body = export_service.to_pdf(rows, "Lexora document report",
                                         f"Prepared for {user.name}. Filters: {filters}. Only documents this account may see.")
            mime = "application/pdf"
        return Response(body, media_type=mime,
                        headers={"Content-Disposition": f"attachment; filename=lexora_documents_{stamp}.{format}"})

    def rows():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "reference", "filename", "owner", "type", "sub_type", "status", "confidence", "risk_score",
                    "routed_to", "reasons", "uploaded_utc", "updated_utc"])
        yield buf.getvalue()
        for d in db.scalars(stmt.limit(EXPORT_LIMIT)).unique():
            buf.seek(0)
            buf.truncate()
            w.writerow(record(d))
            yield buf.getvalue()

    name = f"lexora_documents_{stamp}.csv"
    return StreamingResponse(rows(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@router.get("/activity")
def agent_activity(limit: int = Query(30, ge=1, le=200), _: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(AgentLog, Document).join(WorkflowRun, AgentLog.workflow_id == WorkflowRun.id)
                      .join(Document, WorkflowRun.document_id == Document.id)
                      .where(Document.deleted_at.is_(None)).order_by(AgentLog.id.desc()).limit(limit)).unique().all()
    return [{"id": a.id, "agent": a.agent_name, "action": a.action, "success": a.success, "duration_ms": a.duration_ms,
             "timestamp": _as_utc(a.timestamp), "document_id": d.id, "document": d.reference or d.filename}
            for a, d in rows]


@router.get("/audit")
def audit_log(_: User = Depends(require_admin), db: Session = Depends(get_db), user_id: int | None = None,
              category: str | None = None, q: str | None = Query(None, max_length=100),
              days: int | None = Query(None, ge=1, le=365), entity_type: str | None = None, entity_id: int | None = None,
              page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), sort: str | None = None):
    repo = AuditRepository(db)
    pg = repo.paginate(repo.search(user_id, category, q, utcnow() - timedelta(days=days) if days else None,
                                   entity_type, entity_id), page, page_size, sort)
    items = []
    for a in pg.items:
        o = AuditOut.model_validate(a)
        o.user_name = a.user.name if a.user else "System"
        items.append(o)
    return {"items": items, "total": pg.total, "page": pg.page, "page_size": pg.page_size, "pages": pg.pages}
