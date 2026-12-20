# Lexora architecture

## System
```mermaid
flowchart TB
  subgraph FE[React SPA, served by FastAPI on the same origin; pages loaded on demand]
    D[Dashboards and digital board] --- DOC[Documents and trash] --- R[Reports] --- S[Settings: account, security, policy, approval rules, model, users, departments] --- C[Assistant]
  end
  subgraph BE[FastAPI]
    MW[Middleware: request ID, security headers, per-IP rate limits, access and activity log] --> API[Routers]
    API --> SV[Services: auth, access, documents, reports, policy, rules, chatbot, model, training]
    SV --> RP[Repositories: all SQL lives here]
    SV --> OR[Workflow orchestrator]
    OR --> I[Ingestion] --> X[Extraction + OCR] --> CL[Classification] --> DE[Decision + routing] --> ES[Escalation] --> N[Notification]
    SV --> AS[Assistant: retrieval, LLM, grounding check, rule engine]
    SV --> LR[Learning loop: queue, retrain subprocess, gate, versions]
  end
  subgraph DL[Data]
    DB[(SQLite / PostgreSQL via SQLAlchemy 2 + Alembic)]
    FS[/DATA_DIR/uploads: files named by random storage key/]
    ML[/DATA_DIR/models: versioned TF-IDF + classifier, atomic pointer/]
  end
  FE -- "Bearer access token (memory) + httpOnly refresh cookie" --> MW
  RP --> DB
  OR --> RP
  I --> FS
  CL --> ML
  LR --> ML
  AS -. "optional: Ollama / OpenAI-compatible" .-> LLM[(Local language model and embeddings)]
```

Layering rule: routers validate input and check permissions; services hold business logic; repositories are the only place that builds queries.
Agents receive a context (session, document, policy) and never read configuration directly. This keeps policy changes and a database switch out of the agent code.

## Database (21 tables; the core relations below)
```mermaid
erDiagram
    DEPARTMENTS ||--o{ USERS : "has (SET NULL)"
    USERS ||--o{ USER_SESSIONS : "signs in on (CASCADE)"
    USERS ||--o{ LOGIN_HISTORY : "attempts (SET NULL)"
    LOGIN_HISTORY ||--o| USER_SESSIONS : "opened (SET NULL)"
    USERS ||--o{ PASSWORD_RESET_TOKENS : "requests (CASCADE)"
    USERS ||--o{ DOCUMENTS : "owns (RESTRICT)"
    USERS ||--o{ DOCUMENTS : "reviews (SET NULL)"
    DOCUMENTS ||--o{ WORKFLOW_RUNS : "processed by (CASCADE)"
    WORKFLOW_RUNS ||--o{ AGENT_LOGS : "records (CASCADE)"
    DOCUMENTS ||--o{ DOCUMENT_FINDINGS : "explained by (CASCADE)"
    DOCUMENTS ||--o{ APPROVALS : "decided in (CASCADE)"
    USERS ||--o{ APPROVALS : "decides (RESTRICT)"
    USERS ||--o{ NOTIFICATIONS : "receives (CASCADE)"
    USERS ||--o{ CHAT_MESSAGES : "sends (CASCADE)"
    USERS ||--o{ AUDIT_LOGS : "acts (SET NULL)"
    DOCUMENTS ||--o| DOCUMENT_EMBEDDINGS : "indexed as (CASCADE)"
    DOCUMENTS ||--o| TRAINING_EXAMPLES : "corrected into (CASCADE)"
    MODEL_VERSIONS ||--o{ TRAINING_EXAMPLES : "used in (SET NULL)"
    DEPARTMENTS ||--o| DEPARTMENT_RULES : "limited by (CASCADE)"
    APPROVAL_AMOUNT_TIERS { float min_amount
                float max_amount
                string required_role }
    PARTNER_RULES { string partner_code UK }
    DOCTYPE_RULES { string doc_type UK }
    APP_SETTINGS { string key PK }
    DOCUMENTS { int id PK
                int user_id FK
                string storage_key UK
                string sha256
                string status
                int risk_score
                int version_id
                string required_role
                datetime deleted_at }
```

All timestamps are stored in UTC (`UTCDateTime` type). JSON columns use a portable type that becomes JSONB on PostgreSQL.
Constraint names follow a single naming convention, so Alembic migrations stay identical across databases.

## Request lifecycle
1. `RequestContextMiddleware` assigns a request ID and stores it in a context variable used by logs and audit rows.
2. `get_principal` decodes the access token and checks that its session row is still active (so revocation is immediate).
3. The router validates the body with Pydantic and calls a service.
4. The service works through repositories inside one SQLAlchemy session. `get_db` rolls back on any error.
5. Errors map to `{detail, code, request_id}`: integrity violations become 409, stale versions 409 `stale_record`, a database outage 503.
6. The middleware writes the access log and, for tracked actions or denials, an `audit_logs` row.

## Session flow
```
POST /api/auth/login ─► login_history row ─► user_sessions row (refresh hash) ─► access token (15 min) + Set-Cookie lexora_refresh
POST /api/auth/refresh ─► hash lookup ─► rotate token (old hash replaced) ─► new access token
POST /api/auth/logout  ─► session revoked, login_history.logout_at set, cookie cleared
password change / reset / role change / deactivation ─► sessions revoked server-side
```

## Policy
The thresholds the agents use are kept in `app_settings` as one validated Pydantic model.
They are cached for five seconds, edited in Settings → Policy, and every change is audited as `field: old -> new`.

## Roles and approval levels
`app/core/roles.py`: employee < manager < admin < senior_admin. `app/services/access.py` is the single place that
decides what a user sees (`visible_documents`, `can_view`) and whether they may decide an escalated document
(`review_refusal`: level, department for managers, never one's own). Routers, the queue, reports and the
assistant all use it, so the rule cannot differ between screens.

## Decision and routing
`DecisionAgent` first runs the business rules and risk check (`decide()`, pure and unit-tested), then
`app/agents/routing.py` applies the approval rules from `rules_service.load_rules()` (cached five seconds,
cleared on every change). Routing can only escalate or raise the required level, never approve; a rejection
stays a rejection unless automatic rejection is switched off. The level is stored in `documents.required_role`;
`EscalationAgent` assigns the least-busy reviewer at the lowest sufficient role. Evaluations and the model gate
call `decide()` without rules, so their numbers are not affected by local rule settings.

## Extraction and OCR
Text PDFs and Word files are read directly (no OCR). Scanned pages get one Tesseract reading; a second,
pre-processed reading (`app/utils/image_preprocess.py`) runs only when the first is missing a field the decision
needs, and the better of the two is kept. Each agent's duration is stored in `agent_logs.duration_ms`.

## Reliability
Processing runs as a FastAPI background task. If the server stops mid-run, the document stays Pending or
Processing; after 10 minutes its owner or an administrator can retry it, which adds a new `workflow_runs` row
to the same document (never a copy) and is refused once a person has decided it. At start-up,
`resume_interrupted()` re-queues every document a stop left unfinished (one server process is assumed). A persistent
job queue (e.g. a database-backed worker) would be needed for several server processes; it is not implemented.

## Assistant
`chatbot_service.chat()`: action requests are refused first; otherwise the optional language model answers from
documents retrieved within the user's permissions (`assistant/retrieval.py`: named references, then embeddings
or TF-IDF). `assistant/grounding.py` discards any reply containing a figure or reference not in the context,
and the rule engine answers instead. The rule engine alone handles greetings, counts, lists, follow-ups and
summaries. Repeated sends within five seconds are answered once.

## Learning from reviewers
A reviewer's type correction becomes a masked training example. With the two-person rule, another administrator
accepts it. *Retrain* runs `app/ml/retrain.py` in a subprocess, writes a new version under `DATA_DIR/models`,
and the gate (`app/ml/gate.py`) compares it with the live model on held-back and hand-made sets. Only a version
that passed can be activated; the pointer file is replaced atomically, and rollback is one click.

## Rate limiting
`app/core/rate_limit.py`: sliding-window limits per IP on sign-in, sign-up, forgot-password and reset,
answered with 429 and `Retry-After`.
