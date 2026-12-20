"""
app/core/errors.py
Application errors and their HTTP mapping. Every error response has the same shape:

    {"detail": "<message for people>", "code": "<machine code>", "request_id": "<id>"}
"""
import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("lexora.errors")


class AppError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFound(AppError):
    status, code = 404, "not_found"


class Forbidden(AppError):
    status, code = 403, "forbidden"


class Unauthorized(AppError):
    status, code = 401, "unauthorized"


class Conflict(AppError):
    status, code = 409, "conflict"


class ValidationFailed(AppError):
    status, code = 422, "validation_failed"


def _body(request: Request, message: str, code: str, status: int, extra: dict | None = None):
    rid = getattr(request.state, "request_id", None)
    return JSONResponse(status_code=status, content={"detail": message, "code": code, "request_id": rid, **(extra or {})},
                        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None)


def register_error_handlers(app):
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        return _body(request, exc.message, exc.code, exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        return _body(request, str(exc.detail), {401: "unauthorized", 403: "forbidden", 404: "not_found",
                                                405: "method_not_allowed"}.get(exc.status_code, "http_error"),
                     exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        msgs = []
        for e in exc.errors():
            field = ".".join(str(p) for p in e.get("loc", [])[1:])
            msg = str(e.get("msg", "invalid")).replace("Value error, ", "")
            msgs.append(f"{field}: {msg}" if field else msg)
        return _body(request, "; ".join(msgs) or "Invalid request", "validation_failed", 422,
                     {"errors": [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]})

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        log.warning("Integrity error: %s", exc.orig)
        return _body(request, "This change conflicts with existing data (duplicate or missing related record).",
                     "integrity_error", 409)

    @app.exception_handler(StaleDataError)
    async def _stale(request: Request, exc: StaleDataError):
        return _body(request, "Someone else changed this record a moment ago. Reload and try again.",
                     "stale_record", 409)

    @app.exception_handler(OperationalError)
    async def _db_down(request: Request, exc: OperationalError):
        log.error("Database error: %s", exc.orig)
        return _body(request, "The database is busy or unavailable. Try again in a moment.", "database_unavailable", 503)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return _body(request, "Something went wrong on the server. It has been logged.", "server_error", 500)
