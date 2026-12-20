"""
app/workflow/orchestrator.py
Central workflow orchestrator - the ONLY code that changes a document's status.

Runs the six agents in order, stores every agent execution in agent_logs, writes the
decision reasons and risk signals to document_findings, and commits after each stage so
the live dashboard can follow along. A crash in any agent ends in ESCALATED (a person looks),
never in a half-written state.

    PENDING -> UNDER_REVIEW -> APPROVED | REJECTED | ESCALATED
    ESCALATED -> (authorised reviewer) -> APPROVED | REJECTED
"""
import logging
from datetime import timedelta
import time
import traceback

from sqlalchemy.orm import Session

from app.agents.base import AgentResult
from app.agents.classification_agent import ClassificationAgent
from app.agents.decision_agent import DecisionAgent
from app.agents.escalation_agent import EscalationAgent
from app.agents.extraction_agent import ExtractionAgent
from app.agents.ingestion_agent import IngestionAgent
from app.agents.notification_agent import NotificationAgent, notify_human_decision
from app.config import settings
from app.core.errors import Conflict, Forbidden
from app.database.base import utcnow
from app.database.connection import SessionLocal
from app.database.models import Approval, DocStatus, Document, User, WorkflowRun
from app.repositories.documents import DocumentRepository, WorkflowRepository
from app.services.auth_service import audit
from app.services.policy import get_policy

log = logging.getLogger(__name__)

PIPELINE = [IngestionAgent(), ExtractionAgent(), ClassificationAgent(), DecisionAgent(), EscalationAgent()]
NOTIFIER = NotificationAgent()
STAGES = [(a.stage, a.name) for a in PIPELINE] + [(NOTIFIER.stage, NOTIFIER.name)]
STATUS_OF = {"APPROVE": DocStatus.APPROVED, "REJECT": DocStatus.REJECTED, "ESCALATE": DocStatus.ESCALATED}


def _run_agent(db: Session, run: WorkflowRun, agent, ctx) -> AgentResult:
    run.current_stage = agent.stage
    db.commit()                                         # the dashboard polls and sees the new stage
    t0 = time.perf_counter()
    try:
        result = agent.run(ctx)
    except Exception as e:                              # an agent bug must not leave the document stuck
        log.exception("%s failed on document %s", agent.name, ctx["document"].id)
        result = AgentResult(f"Unexpected error: {e}", {"trace": traceback.format_exc()[-1500:]},
                             success=False, stop=True)
    WorkflowRepository(db).log(run, agent.name, result.action, result.output, result.success,
                               int((time.perf_counter() - t0) * 1000))
    db.commit()
    if settings.step_delay:
        time.sleep(settings.step_delay)
    return result


def _index_for_assistant(db, doc):
    """Make the finished document searchable by meaning. Optional: never affects the workflow result."""
    try:
        from app.services.assistant.retrieval import index_documents
        if index_documents(db, [doc]):
            db.commit()
    except Exception as e:  # noqa: BLE001 - embedding model off or unreachable
        db.rollback()
        log.info("Document %s not indexed for semantic search: %s", doc.id, e)


def process_document(document_id: int):
    """Run the full pipeline in its own session (called from a background task)."""
    db = SessionLocal()
    try:
        docs, runs = DocumentRepository(db), WorkflowRepository(db)
        doc = docs.get(document_id)
        if doc is None or doc.deleted_at is not None:
            return
        policy = get_policy()
        run = runs.create(document_id=doc.id, current_stage="ingestion")
        doc.status = DocStatus.UNDER_REVIEW
        db.commit()

        ctx = {"db": db, "document": doc, "run": run, "policy": policy}
        stopped = None
        for agent in PIPELINE:
            res = _run_agent(db, run, agent, ctx)
            if res.stop:
                stopped = res
                break

        if stopped is not None:                         # unreadable / invalid file: a person must look
            ctx["decision"] = {"decision": "ESCALATE", "reasons": [stopped.action], "risk_score": 50, "risk_flags": []}
            _run_agent(db, run, EscalationAgent(), ctx)
            reasons, flags, final = [stopped.action], [{"flag": "File could not be processed", "points": 50}], DocStatus.ESCALATED
            doc.risk_score = 50
            doc.required_role = policy.default_review_role
            run.error = stopped.action
        else:
            d = ctx["decision"]
            doc.document_type = ctx["category"]
            doc.sub_type = ctx.get("sub_type")
            doc.confidence = round(float(ctx["confidence"]), 4)
            doc.reference = d["reference"]
            doc.fields = d["fields"]
            doc.risk_score = int(d["risk_score"])
            doc.routed_to = d["routed_to"]
            doc.required_role = d.get("required_role") or (policy.default_review_role if d["decision"] == "ESCALATE"
                                                           else None)
            run.class_scores = ctx.get("scores")
            run.entities = ctx.get("entities")
            run.field_completeness = d["completeness"]
            reasons, flags, final = d["reasons"], d["risk_flags"], STATUS_OF[d["decision"]]
        if final == DocStatus.ESCALATED and ctx.get("reviewer"):
            doc.assigned_reviewer_id = ctx["reviewer"].id
        if ctx.get("text") is not None:
            doc.extracted_text = ctx["text"]
            doc.extraction_method = ctx.get("extraction_method")
        docs.replace_findings(doc, run, reasons, flags)
        doc.status = final
        run.decision, run.confidence = final, doc.confidence
        ctx["final_status"] = final
        _run_agent(db, run, NOTIFIER, ctx)
        run.current_stage, run.finished_at = "done", utcnow()
        audit(db, None, f"workflow.{final.lower()}", "document", doc.id, "; ".join(reasons)[:500])
        db.commit()
        _index_for_assistant(db, doc)
    except Exception:
        log.exception("Workflow crashed for document %s", document_id)
        db.rollback()
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status = DocStatus.ESCALATED
            doc.required_role = doc.required_role or get_policy().default_review_role
            run = doc.latest_run
            if run is not None and run.finished_at is None:
                run.error, run.finished_at, run.current_stage = "The workflow stopped unexpectedly", utcnow(), "done"
            DocumentRepository(db).replace_findings(doc, None, ["The workflow stopped unexpectedly - review manually"], [])
            db.commit()
    finally:
        db.close()


RETRY_STUCK_AFTER = timedelta(minutes=10)


def retry_refusal(doc: Document) -> str | None:
    """A document can be run again only when its last run failed or never finished, and no person has decided
    it. Re-running never creates a second document: it adds a new run (attempt) to the same one."""
    if doc.deleted_at is not None:
        return "This document is in the bin."
    if doc.approvals:
        return "A reviewer has already decided this document."
    run = doc.latest_run
    if doc.status in (DocStatus.PENDING, DocStatus.UNDER_REVIEW):
        # only once it has clearly stopped: a run that is about to start or still going is never doubled
        since = run.started_at if (run and doc.status == DocStatus.UNDER_REVIEW) else (doc.updated_at or doc.created_at)
        if utcnow() - since < RETRY_STUCK_AFTER:
            return "The agents are still working on this document."
        return None
    if doc.status == DocStatus.ESCALATED and (run is None or run.error):
        return None
    return "This document was processed successfully; there is nothing to retry."


def retry_document(db: Session, doc: Document, actor: User, ip: str | None = None) -> Document:
    refusal = retry_refusal(doc)
    if refusal:
        raise Conflict(refusal, "not_retryable")
    run = doc.latest_run
    if run is not None and run.finished_at is None:
        run.error, run.finished_at = "Stopped; the document was sent through the agents again", utcnow()
    doc.status = DocStatus.PENDING
    audit(db, actor.id, "workflow.retry", "document", doc.id, f"attempt {len(doc.runs) + 1}", ip)
    db.commit()
    return doc


def resume_interrupted(db: Session) -> list[int]:
    """At start-up no run can still be going (one server process), so every document left Pending or Processing
    by a stop or crash is marked and queued again. Documents a person has decided are never touched. Each one
    gets a new run on the same document: no copies."""
    from sqlalchemy import select
    ids = []
    for doc in db.scalars(select(Document).where(Document.status.in_([DocStatus.PENDING, DocStatus.UNDER_REVIEW]),
                                                 Document.deleted_at.is_(None))).unique():
        if doc.approvals:
            continue
        run = doc.latest_run
        if run is not None and run.finished_at is None:
            run.error, run.finished_at = "Interrupted by a server restart; processed again", utcnow()
        doc.status = DocStatus.PENDING
        audit(db, None, "workflow.resumed", "document", doc.id, "after a server restart")
        ids.append(doc.id)
    db.commit()
    return ids


def record_human_decision(db: Session, doc: Document, reviewer: User, approve: bool, comments: str | None,
                          seen_version: int | None = None, ip: str | None = None,
                          corrected_type: str | None = None) -> Document:
    """A reviewer's decision. corrected_type (optional) fixes the document type and queues a training example;
    an unsure prediction that the reviewer kept is queued as a confirmation (app/services/training_service.py)."""
    if doc.status != DocStatus.ESCALATED:
        raise Conflict(f"Document {doc.id} is {doc.status.lower().replace('_', ' ')}; only escalated documents "
                       "need a reviewer.", "not_escalated")
    if seen_version is not None and seen_version != doc.version_id:
        raise Conflict("This document changed after you opened it. Reload and check again.", "stale_record")
    from app.services.access import review_refusal
    refusal = review_refusal(reviewer, doc)                # approval level, department, own document
    if refusal:
        raise Forbidden(refusal, "approval_level")
    decision = DocStatus.APPROVED if approve else DocStatus.REJECTED
    from app.services.training_service import record_from_review
    record_from_review(db, doc, reviewer, corrected_type)
    db.add(Approval(document_id=doc.id, reviewer_id=reviewer.id, decision=decision, comments=comments))
    doc.status = decision
    notify_human_decision(db, doc, reviewer, decision, comments)
    audit(db, reviewer.id, f"review.{decision.lower()}", "document", doc.id, comments, ip)
    db.commit()
    db.refresh(doc)
    return doc
