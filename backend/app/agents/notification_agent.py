"""
app/agents/notification_agent.py
Agent 6 - turns workflow events into notifications for the owner and the reviewer.
"""
from app.agents.base import Agent, AgentResult
from app.database.models import Notification

LEVEL = {"APPROVED": "success", "REJECTED": "danger", "ESCALATED": "warning"}


def label(doc):
    return doc.reference or doc.filename


def notify(db, user_id, message, level="info", document_id=None):
    db.add(Notification(user_id=user_id, message=message[:500], level=level, document_id=document_id))
    _email(db, user_id, message, document_id)


def _email(db, user_id, message, document_id):
    """Send the same notice by e-mail when an e-mail provider is configured (EMAIL_NOTIFICATIONS=true, the default).
    It runs in a background thread, so a slow or broken mail server never delays or fails a document."""
    from app.config import settings
    from app.services.email_service import email_enabled, send_email
    if not (settings.email_notifications and email_enabled()):
        return
    from app.database.models import User
    user = db.get(User, user_id)
    if user is None or not user.email:
        return
    import threading
    link = f"{settings.frontend_url.rstrip('/')}/documents" + (f"?open={document_id}" if document_id else "")
    body = f"{message}\n\nOpen Lexora: {link}\n\nThis is an automatic message from Lexora."
    subject = "Lexora: " + (message.split(". ")[0][:90])
    threading.Thread(target=send_email, args=(user.email, subject, body), daemon=True, name="lexora-mail").start()


class NotificationAgent(Agent):
    name = "Notification Agent"
    stage = "notification"

    def run(self, ctx):
        db, doc = ctx["db"], ctx["document"]
        status = ctx["final_status"]
        reason = (ctx.get("decision") or {}).get("reasons", [""])[0] if ctx.get("decision") else ctx.get("error", "")
        policy = ctx.get("policy")
        tell_owner = getattr(policy, "notify_owner_on_decision", True)
        tell_reviewer = getattr(policy, "notify_reviewer_on_escalation", True)
        sent = []
        if status == "ESCALATED":
            if tell_owner:
                notify(db, doc.user_id, f"{label(doc)} needs a human review. Reason: {reason}", "warning", doc.id)
                sent.append("owner")
            reviewer = ctx.get("reviewer")
            if tell_reviewer and reviewer and reviewer.id != doc.user_id:
                notify(db, reviewer.id, f"Review needed: {label(doc)} from {doc.owner.name}. {reason}", "warning", doc.id)
                sent.append("reviewer")
        elif tell_owner:
            routed = (ctx.get("decision") or {}).get("routed_to")
            extra = f" and forwarded to {routed}" if routed and routed not in ("Filed",) else ""
            notify(db, doc.user_id, f"{label(doc)} was {status.lower()} by the AI agents{extra}. {reason}",
                   LEVEL.get(status, "info"), doc.id)
            sent.append("owner")
        return AgentResult(f"Notified {' and '.join(sent)}" if sent else "No notifications (switched off in Settings)",
                           {"recipients": sent, "status": status})


def notify_human_decision(db, doc, reviewer, decision, comments):
    from app.services.policy import get_policy
    if not get_policy().notify_owner_on_decision:
        return
    note = f" Note: {comments}" if comments else ""
    notify(db, doc.user_id, f"{label(doc)} was {decision.lower()} by {reviewer.name}.{note}", LEVEL[decision], doc.id)
