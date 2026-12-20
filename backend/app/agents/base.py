"""
app/agents/base.py
Common shape for every agent. Agents never write the document status themselves:
they return an AgentResult and the orchestrator applies it and logs it.
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentResult:
    action: str                                 # one-line summary stored in agent_logs.action
    output: dict[str, Any] = field(default_factory=dict)
    success: bool = True
    stop: bool = False                          # True -> orchestrator ends the pipeline here


class Agent:
    name = "agent"
    stage = "agent"                             # stage key shown on the dashboard

    def run(self, ctx: dict) -> AgentResult:    # pragma: no cover - interface
        raise NotImplementedError
