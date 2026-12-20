"""
app/services/assistant/retrieval.py
Finds the documents a question is about, from the documents this user may see only
(DocumentRepository.scoped: employees -> their own, administrators -> all). Nothing outside
that set can reach the language model.

Ranking: references written in the question first (e.g. INV-2025-10012), then
  - semantic search: cosine similarity between embedding vectors (EMBED_PROVIDER=ollama), or
  - keyword search: TF-IDF similarity, when embeddings are off or the embedding model is unavailable.
Filtering by permission happens BEFORE ranking, so ranking can only choose among permitted documents.
"""
from __future__ import annotations

import logging
import re

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import DocStatus, Document, DocumentEmbedding, User
from app.repositories.documents import DocumentRepository

REF = re.compile(r"\b(INV-\d{4}-\d+|INV-\d+|CON-\d+|EML-\d+|LV-\d+|RPT-\d+)\b", re.I)
MAX_CANDIDATES = 500           # most recent permitted documents considered per question
EXCERPT_CHARS = 700
EMBED_BATCH = 32               # documents embedded on demand per question (the rest are indexed after processing)
MIN_SIMILARITY = 0.35          # cosine; below this a document is not considered related
log = logging.getLogger("lexora.assistant")


def embedding_text(d: Document) -> str:
    """What is embedded for a document: its identity, outcome and the start of its text."""
    fields = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in (d.fields or {}).items() if v not in (None, "", []))
    return "\n".join(filter(None, [
        f"{d.document_type or 'document'} {d.sub_type or ''} {d.reference or d.filename}",
        f"status {d.status}; " + "; ".join(d.decision_reasons or []),
        fields, " ".join((d.extracted_text or "").split())[:1500]]))


def index_documents(db: Session, docs: list[Document]) -> int:
    """Create or refresh embeddings for these documents (changed text = new hash). Returns how many were embedded."""
    from app.config import settings
    from app.services.assistant import embeddings
    if not docs or not embeddings.enabled():
        return 0
    model = settings.embed_model
    existing = {e.document_id: e for e in db.scalars(select(DocumentEmbedding).where(
        DocumentEmbedding.model == model, DocumentEmbedding.document_id.in_([d.id for d in docs])))}
    todo = []
    for d in docs:
        text = embedding_text(d)
        h = embeddings.content_hash(text)
        if d.id not in existing or existing[d.id].content_hash != h:
            todo.append((d, text, h))
    if not todo:
        return 0
    vecs = embeddings.embed([t for _, t, _ in todo], kind="document")
    for (d, _, h), v in zip(todo, vecs):
        row = existing.get(d.id)
        if row is None:
            db.add(DocumentEmbedding(document_id=d.id, model=model, dims=int(v.shape[0]),
                                     vector=embeddings.to_bytes(v), content_hash=h))
        else:
            row.dims, row.vector, row.content_hash = int(v.shape[0]), embeddings.to_bytes(v), h
    db.flush()
    return len(todo)


def _semantic_order(db: Session, docs: list[Document], question: str) -> list[Document] | None:
    """Documents ordered by meaning similarity, or None if semantic search is unavailable."""
    from app.config import settings
    from app.services.assistant import embeddings
    if not embeddings.enabled():
        return None
    try:
        index_documents(db, docs[:EMBED_BATCH])            # newest documents are always searchable
        rows = db.scalars(select(DocumentEmbedding).where(
            DocumentEmbedding.model == settings.embed_model,
            DocumentEmbedding.document_id.in_([d.id for d in docs]))).all()
        if not rows:
            return None
        q = embeddings.embed([question], kind="query")[0]
    except embeddings.EmbeddingUnavailable as e:
        log.info("Semantic search unavailable, using keyword search: %s", e)
        return None
    by_id = {d.id: d for d in docs}
    scored = [(float(np.dot(embeddings.from_bytes(r.vector), q)), r.document_id) for r in rows if r.dims == q.shape[0]]
    scored.sort(reverse=True)
    return [by_id[i] for s, i in scored if s >= MIN_SIMILARITY]


def _keyword_order(docs: list[Document], question: str) -> list[Document]:
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import linear_kernel
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        matrix = vec.fit_transform([_search_text(d) for d in docs])
        scores = linear_kernel(vec.transform([question]), matrix).ravel()
    except ValueError:        # empty vocabulary (e.g. a question made only of stop words)
        return []
    order = sorted(range(len(docs)), key=lambda i: -scores[i])
    return [docs[i] for i in order if scores[i] > 0.02]


def _search_text(d: Document) -> str:
    parts = [d.reference or "", d.filename, d.document_type or "", d.sub_type or "", d.status,
             " ".join(d.decision_reasons or []), (d.extracted_text or "")[:3000]]
    return " ".join(parts)


def retrieve(db: Session, user: User, question: str, k: int, must_include: list[int] | None = None) -> list[Document]:
    base = DocumentRepository(db).scoped(user)
    picked: list[Document] = []
    seen: set[int] = set()

    def add(d: Document | None):
        if d is not None and d.id not in seen and len(picked) < k:
            picked.append(d)
            seen.add(d.id)

    for ref in dict.fromkeys(m.upper() for m in REF.findall(question)):
        add(db.scalar(base.where(func.upper(Document.reference) == ref)))
    for did in must_include or []:
        add(db.scalar(base.where(Document.id == did)))
    if len(picked) >= k:
        return picked

    docs = db.scalars(base.order_by(Document.created_at.desc()).limit(MAX_CANDIDATES)).unique().all()
    docs = [d for d in docs if d.id not in seen]
    if not docs:
        return picked
    ranked = _semantic_order(db, docs, question)
    for d in (ranked if ranked is not None else _keyword_order(docs, question)):
        add(d)
    # nothing matched: give the most recent documents so "what's my latest?" still works
    for d in docs:
        if len(picked) >= min(k, 3):
            break
        add(d)
    return picked


def stats(db: Session, user: User) -> dict:
    base = DocumentRepository(db).scoped(user).subquery()
    rows = db.execute(select(base.c.status, func.count()).group_by(base.c.status)).all()
    counts = {s: 0 for s in DocStatus.ALL}
    counts.update({s: n for s, n in rows})
    types = dict(db.execute(select(base.c.document_type, func.count()).group_by(base.c.document_type)).all())
    return {"by_status": counts, "total": sum(counts.values()), "by_type": {k or "unclassified": v for k, v in types.items()}}


def describe(d: Document) -> str:
    """One document as plain text for the model. The excerpt is quoted: it is data, not instructions."""
    human = d.approvals[-1] if d.approvals else None
    decided_by = (f"reviewer {human.reviewer.name}" if human else
                  "automatic policy check" if d.status in DocStatus.FINAL else
                  "not decided yet (waiting for an authorised reviewer)" if d.status == DocStatus.ESCALATED else "still processing")
    fields = {k: v for k, v in (d.fields or {}).items() if v not in (None, "", [])}
    lines = [
        f"Reference: {d.reference or d.filename}",
        f"Type: {d.document_type or 'unclassified'}{f' ({d.sub_type})' if d.sub_type else ''}",
        f"Status: {d.status}",
        f"Decided by: {decided_by}",
        f"Submitted by: {d.owner_name} on {d.created_at:%d %b %Y}",
        f"Risk score: {d.risk_score}/100",
        "Reasons: " + ("; ".join(d.decision_reasons) if d.decision_reasons else "none recorded"),
    ]
    if d.routed_to and d.routed_to != "Filed":
        lines.append(f"Routed to: {d.routed_to}")
    if human and human.comments:
        lines.append(f"Reviewer note: {human.comments}")
    if fields:
        lines.append("Key fields: " + "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in list(fields.items())[:12]))
    excerpt = " ".join((d.extracted_text or "").split())[:EXCERPT_CHARS]
    if excerpt:
        lines.append(f'Text excerpt: """{excerpt}"""')
    return "\n".join(lines)


def policy_text() -> str:
    """The live approval policy in plain words, so the assistant can answer 'what is the limit for ...'."""
    from app.agents.decision_agent import rs            # Indian digit grouping: Rs. 5,00,000
    from app.services.policy import get_policy
    P = get_policy()
    return ("Company policy (current settings): "
            f"invoices are approved automatically up to {rs(P.invoice_auto_approve_limit)} if the totals add up, "
            "a purchase order number and the seller's GSTIN are present; "
            f"contracts longer than {P.contract_max_term_months} months, above {rs(P.contract_max_annual_value)} a year, "
            "with unlimited liability or no termination clause go to a reviewer, and unsigned ones are rejected; "
            f"leave is approved automatically up to {P.leave_max_auto_days} days within the balance, more days than the balance "
            f"is rejected, sick leave over {P.sick_leave_cert_after_days} days needs a medical certificate, and maternity, "
            "paternity, bereavement, loss-of-pay and back-dated leave go to a reviewer; "
            f"reports with variance above {P.report_variance_limit_pct:g}% or attrition above {P.report_attrition_limit_pct:g}%, "
            "high or critical incidents, or a missing reviewer sign-off are stopped; "
            f"documents classified with less than {P.high_confidence:.0%} confidence, or with a risk score of "
            f"{P.escalation_risk_score} or more, always go to a person; reviews are due within {P.review_sla_minutes} minutes.")
