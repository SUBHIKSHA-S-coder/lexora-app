"""
app/agents/escalation_agent.py
Agent 5 - routes escalated documents to an authorised reviewer: among active users who hold the approval level
the document needs (approval rules), the lowest sufficient role (a department's manager for manager-level
documents), then the fewest open escalations; with a review deadline from the SLA in the policy.
"""
from datetime import timedelta

from app.agents.base import Agent, AgentResult
from app.database.base import utcnow
from app.core.roles import Role
from app.repositories.users import UserRepository


class EscalationAgent(Agent):
    name = "Escalation Agent"
    stage = "escalation"

    def run(self, ctx):
        decision = ctx.get("decision", {}).get("decision", "ESCALATE")
        if decision != "ESCALATE":
            return AgentResult("No escalation needed", {"escalated": False})
        policy = ctx["policy"]
        level = ctx.get("decision", {}).get("required_role") or policy.default_review_role
        doc = ctx.get("document")
        owner = getattr(doc, "owner", None)
        reviewer = UserRepository(ctx["db"]).least_busy_reviewer(
            level, owner.department_id if owner else None, exclude_user_id=getattr(doc, "user_id", None))
        if reviewer is None:
            return AgentResult(f"Escalated, but no active {Role.LABEL.get(level, level).lower()} exists to review it",
                               {"escalated": True, "reviewer_id": None, "required_role": level}, success=False)
        risk = ctx.get("decision", {}).get("risk_score", 0)
        priority = "high" if risk >= policy.escalation_risk_score else "normal"
        sla = policy.review_sla_minutes // (2 if priority == "high" else 1)
        ctx["reviewer"] = reviewer
        return AgentResult(f"Assigned to {reviewer.name} ({priority} priority, {Role.LABEL[level].lower()} level)",
                           {"escalated": True, "reviewer_id": reviewer.id, "reviewer": reviewer.name,
                            "required_role": level,
                            "priority": priority, "review_due": (utcnow() + timedelta(minutes=sla)).isoformat()})
