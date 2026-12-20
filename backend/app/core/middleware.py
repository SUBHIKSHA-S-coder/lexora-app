"""
app/core/middleware.py
* Request id   - every request gets X-Request-ID (kept if the proxy sent one), used in logs and errors.
* Access log   - method, path, status, duration for every API call.
* Security headers - CSP, no sniffing, no framing, strict referrer, HSTS in production.
* Activity log - stores reads that services don't audit themselves (document views, downloads,
                 exports, chatbot questions) and every 403 / 5xx response, in audit_logs.
"""
import logging
import re
import time
import uuid
from datetime import timedelta

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.core.logging import request_id_var
from app.database.base import utcnow
from app.database.connection import session_scope
from app.repositories.activity import AuditRepository
from app.utils.security import client_ip, decode_access_token, user_agent

access_log = logging.getLogger("lexora.access")
log = logging.getLogger(__name__)

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-src 'self' blob:; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'")

TRACKED = [
    ("GET", re.compile(r"^/api/documents/(\d+)$"), "document.view", "document"),
    ("GET", re.compile(r"^/api/documents/(\d+)/file$"), "document.download", "document"),
    ("GET", re.compile(r"^/api/workflow/(\d+)$"), "workflow.view", "document"),
    ("GET", re.compile(r"^/api/reports/export$"), "report.export", None),
    ("POST", re.compile(r"^/api/chatbot/message$"), "chatbot.message", None),
]


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = rid
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        ms = int((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = rid
        # security headers
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # the microphone is allowed for Lexora itself (voice questions in the assistant), never for embedded pages
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            response.headers.setdefault("Content-Security-Policy", CSP)
        if settings.environment == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        path = request.url.path
        if path.startswith("/api/") and not (path == "/api/workflow/live" and response.status_code == 200):
            access_log.info("%s %s -> %s (%d ms)", request.method, path, response.status_code, ms,
                            extra={"method": request.method, "path": path, "status": response.status_code,
                                   "duration_ms": ms})
        if path.startswith("/api/"):
            await self._activity(request, response.status_code, rid)
        return response

    async def _activity(self, request, code: int, rid: str):
        path, method = request.url.path, request.method
        hit = None
        for meth, rx, action, etype in TRACKED:
            m = rx.match(path) if meth == method else None
            if m:
                hit = (action, etype, m)
                break
        if hit is None and code not in (403, 500):
            return
        user_id = getattr(request.state, "user_id", None)
        if user_id is None:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                try:
                    user_id = int(decode_access_token(auth[7:])["sub"])
                except Exception:
                    user_id = None
        if hit:
            action, etype, m = hit
            entity_id = int(m.group(1)) if m.groups() else None
            if code >= 400:
                action += "_failed"
        else:
            action, etype, entity_id = ("access.denied" if code == 403 else "server.error"), None, None
        try:
            await run_in_threadpool(_store, user_id, action, etype, entity_id, f"{method} {path} -> {code}",
                                    client_ip(request), user_agent(request), rid)
        except Exception:                       # logging must never break the request
            log.exception("Could not write the activity log")


def _store(user_id, action, etype, entity_id, details, ip, ua, rid):
    with session_scope() as db:
        repo = AuditRepository(db)
        if action.endswith(".view"):        # the detail panel refreshes while agents work: one row per minute
            last = repo.last(user_id, action, entity_id)
            if last is not None and utcnow() - last.timestamp < timedelta(seconds=60):
                return
        repo.record(user_id, action, etype, entity_id, details, ip, ua, rid)
