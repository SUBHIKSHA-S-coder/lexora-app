"""
app/config.py
Environment-based configuration. Every value can be set with an environment variable
or in backend/.env (copy .env.example). Business thresholds are NOT here: they are
stored in the app_settings table and edited by administrators (see services/policy.py).
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent          # backend/
PROJECT_DIR = BACKEND_DIR.parent                               # repository root


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Lexora"
    environment: str = "development"           # development | test | production

    # ── database ── (SQLite by default; set DATABASE_URL=postgresql+psycopg://... to move to PostgreSQL)
    data_dir: Path = BACKEND_DIR / "var"
    database_url: str = ""
    db_echo: bool = False
    auto_migrate: bool = True                  # run Alembic "upgrade head" on start-up

    # ── file storage ──
    upload_dir_name: str = "uploads"
    backup_dir_name: str = "backups"
    max_upload_mb: int = 15
    allowed_extensions: str = ".pdf,.docx,.png,.jpg,.jpeg,.tif,.tiff"
    model_dir: Path = BACKEND_DIR / "app" / "ml"
    dataset_dir: Path = PROJECT_DIR / "dataset" / "raw"

    # ── security ──
    jwt_secret: str = "dev-only-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15             # short-lived; kept in memory by the browser
    refresh_token_days: int = 7                # httpOnly cookie, stored hashed in user_sessions
    cookie_secure: bool = False                # True in production (HTTPS)
    cookie_samesite: str = "lax"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_url: str = "http://localhost:5173"

    # first administrator, created on start-up only if the users table is empty
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_admin_name: str = "Administrator"
    # the first account is a senior administrator: only a senior administrator can grant that role later
    bootstrap_admin_role: Literal["admin", "senior_admin"] = "senior_admin"

    # ── e-mail (password reset and decision notices); see services/email_service.py ──
    # auto = Brevo if BREVO_API_KEY is set, else Resend if RESEND_API_KEY, else SMTP if SMTP_HOST, else none.
    # Use an HTTP API (brevo / resend) on hosts that block SMTP ports. Nothing configured in development
    # = the reset link is logged and shown on screen instead.
    email_provider: Literal["auto", "brevo", "resend", "smtp", "none"] = "auto"
    brevo_api_key: str = ""
    resend_api_key: str = ""
    email_from_address: str = ""                # e.g. lexora.workflow@gmail.com (must be verified by the provider)
    email_from_name: str = "Lexora"
    email_timeout: float = 15.0
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Lexora <no-reply@lexora.local>"
    smtp_tls: bool = True
    # e-mail a copy of each decision / review notification to the person it is for (when a provider is set)
    email_notifications: bool = True

    # ── processing ──
    step_delay: float = 0.0                    # optional pause per agent (seconds) for a slow-motion demo of the
                                               # live view; 0.35 added 2.1 s to every document, 99% of a PDF's time
    process_sync: bool = False                 # tests: run the workflow inside the request
    resume_on_start: bool = True               # restart documents a server stop left half-processed (single process)
    tesseract_cmd: str = ""
    rate_limit_enabled: bool = True   # per-IP limits on sign-in, sign-up and password recovery
    trust_proxy_headers: bool = False # true behind a reverse proxy (Render, nginx) that sets X-Forwarded-For
    ocr_enhance: bool = True          # second, pre-processed OCR pass for scans (see extraction_agent)

    # Assistant language model.
    #   none   = rule-based answers only
    #   ollama = local model via Ollama (documents never leave the machine)
    #   openai = any OpenAI-compatible API, e.g. Groq (https://api.groq.com/openai/v1) - text is sent to that service
    llm_provider: Literal["none", "ollama", "openai"] = "none"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:3b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.1-8b-instant"
    llm_timeout: float = 60.0         # seconds; on timeout the rule-based answer is used
    llm_context_docs: int = 5         # documents passed to the model per question

    # Semantic search for the assistant. none = keyword (TF-IDF) search; ollama = embedding model via Ollama.
    embed_provider: Literal["none", "ollama"] = "none"
    embed_model: str = "nomic-embed-text"

    # ── logging ──
    log_level: str = "INFO"
    log_format: str = "text"                   # text | json
    log_file: str = ""                         # optional rotating file, e.g. var/lexora.log

    @model_validator(mode="after")
    def _production_guard(self):
        if self.environment == "production":
            problems = []
            if self.jwt_secret.startswith("dev-only") or len(self.jwt_secret) < 32:
                problems.append("JWT_SECRET must be a random string of at least 32 characters")
            if not self.cookie_secure:
                problems.append("COOKIE_SECURE must be true (HTTPS)")
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self

    # ── derived ──
    @property
    def is_sqlite(self) -> bool:
        return self.db_url.startswith("sqlite")

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'lexora.db').as_posix()}"

    @property
    def upload_dir(self) -> Path:
        p = self.data_dir / self.upload_dir_name
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def model_store(self) -> Path:
        """Retrained classifiers (DATA_DIR/models/<tag>/). On the persistent disk, so a redeploy keeps them;
        app/ml holds only the shipped baseline. Written only by the retrain process, never by an upload."""
        p = self.data_dir / "models"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def backup_dir(self) -> Path:
        p = self.data_dir / self.backup_dir_name
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def allowed_ext(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_extensions.split(",") if e.strip()}

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
