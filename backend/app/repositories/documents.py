"""Documents, workflow runs, agent logs, findings and approvals."""
from datetime import datetime

from sqlalchemy import or_, select

from app.database.base import utcnow
from app.database.models import (AgentLog, Approval, DocStatus, Document, DocumentFinding, Role, User, WorkflowRun)
from app.repositories.base import Repository


class DocumentRepository(Repository[Document]):
    model = Document
    label = "Document"
    sortable = {"created_at": Document.created_at, "updated_at": Document.updated_at, "status": Document.status,
                "risk_score": Document.risk_score, "confidence": Document.confidence, "reference": Document.reference,
                "filename": Document.filename, "document_type": Document.document_type}
    default_sort = "-created_at"

    def scoped(self, user: User, deleted: bool = False):
        """What this user may see (app/services/access.py). Deleted rows only when asked."""
        from app.services.access import visible_documents
        stmt = select(Document).where(Document.deleted_at.is_not(None) if deleted else Document.deleted_at.is_(None))
        return visible_documents(stmt, user)

    def search(self, user: User, *, status: str | None = None, doc_type: str | None = None, q: str | None = None,
               owner_id: int | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
               deleted: bool = False, min_risk: int | None = None):
        stmt = self.scoped(user, deleted)
        if status:
            stmt = stmt.where(Document.status == status.upper())
        if doc_type:
            stmt = stmt.where(Document.document_type == doc_type)
        if owner_id and user.role != Role.EMPLOYEE:
            stmt = stmt.where(Document.user_id == owner_id)
        if date_from:
            stmt = stmt.where(Document.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Document.created_at < date_to)
        if min_risk is not None:
            stmt = stmt.where(Document.risk_score >= min_risk)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(Document.filename.ilike(like), Document.reference.ilike(like),
                                  Document.sub_type.ilike(like)))
        return stmt

    def permitted(self, user: User, document_id: int, include_deleted: bool = False) -> Document | None:
        doc = self.get(document_id)
        if doc is None or (doc.deleted_at is not None and not include_deleted):
            return None
        return doc

    def duplicate_of(self, doc: Document) -> int | None:
        return self.db.scalar(select(Document.id).where(Document.user_id == doc.user_id, Document.id != doc.id,
                                                        Document.sha256 == doc.sha256, Document.deleted_at.is_(None))
                              .order_by(Document.id).limit(1))

    def live(self, user: User, since: datetime):
        return self.all(self.scoped(user).where(or_(Document.status.in_([DocStatus.PENDING, DocStatus.UNDER_REVIEW]),
                                                    Document.updated_at >= since)).order_by(Document.created_at))

    def review_queue(self):
        return self.all(select(Document).where(Document.status == DocStatus.ESCALATED, Document.deleted_at.is_(None))
                        .order_by(Document.risk_score.desc(), Document.created_at))

    def soft_delete(self, doc: Document, by: User):
        doc.deleted_at, doc.deleted_by_id = utcnow(), by.id
        self.db.flush()

    def restore(self, doc: Document):
        doc.deleted_at, doc.deleted_by_id = None, None
        self.db.flush()

    def replace_findings(self, doc: Document, run: WorkflowRun | None, reasons: list[str], flags: list[dict]):
        """Rewrite the ordered reasons / risk flags for a document in one unit of work."""
        doc.findings.clear()
        self.db.flush()
        for i, r in enumerate(reasons):
            doc.findings.append(DocumentFinding(kind="reason", position=i, message=str(r)[:500], points=0,
                                                run_id=run.id if run else None))
        for i, f in enumerate(flags):
            doc.findings.append(DocumentFinding(kind="risk", position=i, message=str(f["flag"])[:500],
                                                points=int(f.get("points", 0)), run_id=run.id if run else None))
        self.db.flush()


class WorkflowRepository(Repository[WorkflowRun]):
    model = WorkflowRun
    label = "Workflow run"

    def latest_for(self, document_id: int) -> WorkflowRun | None:
        return self.first(select(WorkflowRun).where(WorkflowRun.document_id == document_id)
                          .order_by(WorkflowRun.id.desc()))

    def for_document(self, document_id: int):
        return self.all(select(WorkflowRun).where(WorkflowRun.document_id == document_id).order_by(WorkflowRun.id))

    def log(self, run: WorkflowRun, agent: str, action: str, output: dict | None, success: bool, duration_ms: int):
        return self.db.add(AgentLog(workflow_id=run.id, agent_name=agent, action=action[:255], output=output,
                                    success=success, duration_ms=max(0, duration_ms)))


class ApprovalRepository(Repository[Approval]):
    model = Approval
    label = "Approval"

    def document_ids(self, ids: list[int]) -> set[int]:
        if not ids:
            return set()
        return set(self.db.scalars(select(Approval.document_id).where(Approval.document_id.in_(ids))))
