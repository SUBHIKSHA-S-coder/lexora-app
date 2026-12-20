"""
app/services/report_service.py
Dashboard and report figures, computed with SQL aggregates (GROUP BY) so they stay fast
as the tables grow. Everything is scoped to what the user may see and excludes deleted documents.
"""
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.database.models import (AgentLog, Approval, ChatMessage, Department, DocStatus, Document, Role, User,
                                 WorkflowRun, is_admin)
from app.ml.predict import get_classifier
from app.services.policy import get_policy

AGENTS = ["Ingestion Agent", "Extraction Agent", "Classification Agent", "Decision Agent", "Escalation Agent",
          "Notification Agent"]


def _scope(stmt, user: User):
    stmt = stmt.where(Document.deleted_at.is_(None))
    from app.services.access import visible_documents
    return visible_documents(stmt, user)


def summary(db: Session, user: User, days: int = 14) -> dict:
    p = get_policy()
    status = dict(db.execute(_scope(select(Document.status, func.count()), user).group_by(Document.status)).all())
    total = sum(status.values())

    by_type: dict[str, dict] = {}
    for t, st, n in db.execute(_scope(select(Document.document_type, Document.status, func.count()), user)
                               .group_by(Document.document_type, Document.status)).all():
        row = by_type.setdefault(t or "unclassified", {"type": t or "unclassified", "total": 0, **{s: 0 for s in DocStatus.ALL}})
        row[st] += n
        row["total"] += n

    since = utcnow() - timedelta(days=days - 1)
    day = func.date(Document.created_at)
    per = {}
    for d, st, n in db.execute(_scope(select(day, Document.status, func.count()), user)
                               .where(Document.created_at >= since.replace(hour=0, minute=0, second=0, microsecond=0))
                               .group_by(day, Document.status)).all():
        per.setdefault(str(d), {})[st] = n
    today = utcnow().date()
    keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    per_day = [{"date": k, **{s: per.get(k, {}).get(s, 0) for s in DocStatus.ALL}} for k in keys]

    decided = status.get(DocStatus.APPROVED, 0) + status.get(DocStatus.REJECTED, 0)
    human = db.scalar(_scope(select(func.count(func.distinct(Approval.document_id))).select_from(Approval)
                               .join(Document, Approval.document_id == Document.id), user)) or 0

    dur = db.execute(_scope(select(WorkflowRun.started_at, WorkflowRun.finished_at).select_from(WorkflowRun)
                            .join(Document, WorkflowRun.document_id == Document.id), user)
                     .where(WorkflowRun.finished_at.is_not(None)).order_by(WorkflowRun.id.desc()).limit(500)).all()
    secs = [(f - s).total_seconds() for s, f in dur if f and s]

    conf = db.execute(_scope(select(
        func.sum(case((Document.confidence >= p.high_confidence, 1), else_=0)),
        func.sum(case(((Document.confidence >= p.low_confidence) & (Document.confidence < p.high_confidence), 1), else_=0)),
        func.sum(case((Document.confidence < p.low_confidence, 1), else_=0)),
        func.avg(Document.confidence)), user)).one()
    risk = db.execute(_scope(select(
        func.sum(case((Document.risk_score < 30, 1), else_=0)),
        func.sum(case(((Document.risk_score >= 30) & (Document.risk_score < 60), 1), else_=0)),
        func.sum(case((Document.risk_score >= 60, 1), else_=0))), user)
        .where(Document.status != DocStatus.PENDING)).one()
    overdue = db.scalar(_scope(select(func.count()), user).where(
        Document.status == DocStatus.ESCALATED,
        Document.updated_at < utcnow() - timedelta(minutes=p.review_sla_minutes))) or 0

    out = {
        "total": total,
        "status": {s: status.get(s, 0) for s in DocStatus.ALL},
        "by_type": sorted(by_type.values(), key=lambda r: -r["total"]),
        "per_day": per_day,
        "decided": decided,
        "human_decided": human,
        "auto_decided": max(0, decided - human),
        "automation_rate": round((decided - human) / decided * 100, 1) if decided else 0.0,
        "avg_processing_seconds": round(sum(secs) / len(secs), 2) if secs else 0.0,
        "p95_processing_seconds": round(sorted(secs)[min(len(secs) - 1, int(len(secs) * 0.95))], 2) if secs else 0.0,
        "measured_runs": len(secs),
        "avg_confidence": round(float(conf[3] or 0), 3),
        "confidence_bands": {"high": int(conf[0] or 0), "medium": int(conf[1] or 0), "low": int(conf[2] or 0)},
        "risk": {"low": int(risk[0] or 0), "medium": int(risk[1] or 0), "high": int(risk[2] or 0)},
        "overdue_reviews": overdue,
    }
    if is_admin(user):
        # escalated documents by the level that must decide them (older ones without a level need an admin)
        lvl = dict(db.execute(select(func.coalesce(Document.required_role, "admin"), func.count(Document.id))
                              .where(Document.status == DocStatus.ESCALATED, Document.deleted_at.is_(None))
                              .group_by(func.coalesce(Document.required_role, "admin"))).all())
        out["queues"] = {k: int(lvl.get(k, 0)) for k in ("manager", "admin", "senior_admin")}
        out["agents"] = agent_stats(db)
        out["by_department"] = department_stats(db)
        since = utcnow() - timedelta(hours=24)
        from app.services.assistant import llm
        eng = llm.status()
        out["chatbot"] = {"engine": eng["mode"], "model": eng["model"], "engine_detail": eng["detail"],
                          "llm_answers": db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.engine == "llm")) or 0,
                          "answered": db.scalar(select(func.count(ChatMessage.id))) or 0,
                          "last_24h": db.scalar(select(func.count(ChatMessage.id))
                                                .where(ChatMessage.created_at >= since)) or 0}
        clf = get_classifier()
        m = clf.metrics()
        from app.ml.predict import active_tag
        out["model"] = {"mode": clf.mode, "version": active_tag(), **{k: m.get(k) for k in ("accuracy", "macro_f1", "per_class", "classes",
                                                                   "confusion_matrix", "train_size", "test_size",
                                                                   "trained_at")}}
    return out


def department_stats(db: Session) -> list[dict]:
    """Documents per department of the person who submitted them (live documents only)."""
    rows = db.execute(
        select(func.coalesce(Department.name, "No department"), Document.status, func.count(Document.id))
        .select_from(Document).join(User, Document.user_id == User.id).outerjoin(Department, User.department_id == Department.id)
        .where(Document.deleted_at.is_(None))
        .group_by(func.coalesce(Department.name, "No department"), Document.status)).all()
    out: dict[str, dict] = {}
    for name, status, n in rows:
        r = out.setdefault(name, {"department": name, "total": 0, **{s: 0 for s in DocStatus.ALL}})
        r[status] = n
        r["total"] += n
    return sorted(out.values(), key=lambda r: -r["total"])


def agent_stats(db: Session) -> list[dict]:
    rows = db.execute(select(AgentLog.agent_name, func.count(AgentLog.id), func.avg(AgentLog.duration_ms),
                             func.sum(case((AgentLog.success.is_(False), 1), else_=0)))
                      .group_by(AgentLog.agent_name)).all()
    stats = {n: {"agent": n, "runs": c, "avg_ms": round(a or 0), "p95_ms": 0, "failures": int(f or 0)}
             for n, c, a, f in rows}
    # 95th percentile over the latest 500 runs of each agent: one slow OCR page shows here, not in the average
    for n in stats:
        recent = sorted(d or 0 for d in db.scalars(select(AgentLog.duration_ms).where(AgentLog.agent_name == n)
                                                     .order_by(AgentLog.id.desc()).limit(500)))
        if recent:
            stats[n]["p95_ms"] = round(recent[min(len(recent) - 1, int(len(recent) * 0.95))])
    return [stats.get(n, {"agent": n, "runs": 0, "avg_ms": 0, "p95_ms": 0, "failures": 0}) for n in AGENTS]
