"""
app/agents/ingestion_agent.py
Agent 1 - file validation and intake.

The upload route already rejected bad files; this agent re-checks the stored
file (it must exist and still match its signature), fingerprints it with
SHA-256 and flags exact duplicates the same user uploaded before.
"""
import hashlib
from pathlib import Path

from app.agents.base import Agent, AgentResult
from app.config import settings
from app.database.models import Document
from app.repositories.documents import DocumentRepository
from app.utils.file_validator import FileValidationError, validate_upload


class IngestionAgent(Agent):
    name = "Ingestion Agent"
    stage = "ingestion"

    def run(self, ctx):
        doc: Document = ctx["document"]
        path = Path(settings.upload_dir) / doc.storage_key
        if not path.exists():
            return AgentResult("Stored file is missing", {"storage_key": doc.storage_key}, success=False, stop=True)
        data = path.read_bytes()
        try:
            validate_upload(doc.filename, data)
        except FileValidationError as e:
            return AgentResult(f"File failed validation: {e}", {}, success=False, stop=True)

        sha = hashlib.sha256(data).hexdigest()
        if sha != doc.sha256:                               # file changed on disk after upload
            return AgentResult("Stored file does not match its checksum", {"expected": doc.sha256, "actual": sha},
                               success=False, stop=True)
        ctx["file_path"] = str(path)
        dup = DocumentRepository(ctx["db"]).duplicate_of(doc)
        ctx["duplicate_of"] = dup
        msg = f"Accepted {doc.file_ext.upper().lstrip('.')} file ({len(data) / 1024:.0f} KB)"
        if dup:
            msg += f"; identical to document #{dup}"
        return AgentResult(msg, {"sha256": sha, "size": len(data), "duplicate_of": dup})
