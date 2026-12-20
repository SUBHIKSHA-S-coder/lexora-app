"""
app/main.py
Lexora API.

    cd backend
    python run.py                            # http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from app.api import admin, auth, chatbot, documents, model, notifications, reports, workflow
from app.config import PROJECT_DIR, settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.database.connection import SessionLocal, engine, init_db
from app.ml.predict import get_classifier
from app.services.auth_service import bootstrap_admin

configure_logging()
log = logging.getLogger("lexora")


def _warm_up():
    """Load the slow one-time libraries (spaCy if its model is installed, Tesseract and its language data) in the
    background at start-up, so the first uploaded document does not pay for them. Never blocks start-up and never fails it."""
    import threading

    def run():
        try:
            from app.utils.text_preprocessing import get_nlp
            get_nlp()
        except Exception:  # noqa: BLE001
            pass
        try:
            import app.agents.extraction_agent  # noqa: F401 - applies TESSERACT_CMD
            import pytesseract
            from PIL import Image
            # one tiny reading loads the engine and its language data, so the first real scan does not wait for it
            pytesseract.image_to_string(Image.new("L", (200, 60), 255), config="--psm 6")
        except Exception:  # noqa: BLE001 - Tesseract missing: only scans are affected
            pass
    threading.Thread(target=run, daemon=True, name="lexora-warm-up").start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_migrate:
        init_db()
    with SessionLocal() as db:
        bootstrap_admin(db)
    if settings.resume_on_start and not settings.process_sync:
        import threading
        from app.workflow.orchestrator import process_document, resume_interrupted
        with SessionLocal() as db:
            pending = resume_interrupted(db)
        if pending:
            log.info("Resuming %d document(s) left unfinished by the last stop", len(pending))
            threading.Thread(target=lambda: [process_document(i) for i in pending], daemon=True,
                             name="lexora-resume").start()
    _warm_up()
    log.info("Lexora started (%s) | database: %s | uploads: %s | classifier: %s", settings.environment,
             settings.db_url.split("@")[-1], settings.upload_dir, get_classifier().mode)
    yield
    engine.dispose()


app = FastAPI(title=f"{settings.app_name} API", version="2.0.0", lifespan=lifespan,
              description="Document intelligence and workflow automation with a multi-agent pipeline.",
              docs_url="/docs" if settings.environment != "production" else None, redoc_url=None)

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-Lexora-Client", "X-Request-ID"],
                   expose_headers=["X-Request-ID", "Content-Disposition"])
app.add_middleware(RateLimitMiddleware)          # inner: runs after the request id is set
app.add_middleware(RequestContextMiddleware)
register_error_handlers(app)

for r in (auth.router, admin.users_router, admin.departments_router, admin.settings_router, documents.router,
          workflow.router, reports.router, notifications.router, chatbot.router, model.router):
    app.include_router(r)


@app.get("/api/health", tags=["system"])
def health():
    """Liveness + database check (used by Render's health check)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    body = {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unavailable",
            "classifier": get_classifier().mode, "version": app.version}
    return JSONResponse(body, status_code=200 if db_ok else 503)


# Serve the built React app from the same origin (frontend/dist) - one service, cookies stay first-party.
DIST = PROJECT_DIR / "frontend" / "dist"
if DIST.is_dir():
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found", "code": "not_found"})
        f = (DIST / full_path).resolve()
        if full_path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"}
                                if "/assets/" in f.as_posix() else None)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
