# Lexora: document intelligence and workflow automation

Final-year project 27ASPS016, *Interactive Multi-Agent Chatbot and Digital Board for Intelligent Workflow Automation*.
Batch 27AS029, EGS Pillay Engineering College. Team: R J Jaya Dharshani, S Subhiksha. Guide: Dr. M. Priya.

**Live demo:** https://lexora-b13n.onrender.com (free plan: the first visit may take about a minute; uploaded documents are cleared when it restarts)
**Demo video:** [docs/demo/Lexora_demo.mp4](docs/demo/Lexora_demo.mp4)

Employees upload invoices, contracts, e-mails, leave applications and reports. Six agents validate, read,
classify and check each document against the organisation's policy. Routine, low-risk documents are approved
or rejected automatically. Anything uncertain, sensitive or high-value goes to an authorised reviewer.
Every record lives in one relational database (SQLite by default, PostgreSQL by changing one setting).
That covers users, sessions, sign-ins, documents, agent runs, findings, approvals, notifications, chat, the audit trail and the policy itself.

| Layer | Technology |
|---|---|
| Frontend | React 19 (Vite), Tailwind CSS v4, Recharts, React Router, Axios, Lucide, React Dropzone |
| Backend | Python 3.12+ (3.13 in Docker), FastAPI, Pydantic v2, SQLAlchemy 2.0 ORM, Alembic migrations |
| Database | SQLite (foreign keys enforced, WAL, busy timeout). PostgreSQL-ready (`psycopg` included) |
| Document processing | PyMuPDF, python-docx, Tesseract OCR, spaCy |
| ML | scikit-learn (TF-IDF + Logistic Regression), NumPy |
| Security | Argon2 hashing, short-lived JWT plus rotating httpOnly refresh cookie, server-side sessions, RBAC, lockout, single-use reset tokens, CSP/security headers, request IDs, full audit log |
| Ops | Structured JSON logs, health check, CLI (migrate, create-admin, backup, status), Docker, Render blueprint, docker-compose |

**Documentation:** this README (setup, configuration, roles, rules, testing, API, troubleshooting, deployment) ·
[`docs/architecture/architecture.md`](docs/architecture/architecture.md) (system and data diagrams, agent design) ·
[`docs/project_report/Lexora_Project_Report.md`](docs/project_report/Lexora_Project_Report.md) (report draft with
the evaluation) · [`docs/viva_questions.md`](docs/viva_questions.md) (likely viva questions, answered from the code).

## Results

**Code freeze: 6 December 2026.** The extractor, the classifier, the rules and the thresholds were frozen after the
leave-balance fix and before the final evaluation set (`dataset/realworld/final/`) was written. Nothing is tuned on
the final or real sets; they are run once and reported as they come out.

### On the 2,000-document dataset (template-generated)

| Measure | Result |
|---|---|
| Classifier on the held-out test set: accuracy / macro F1 | **100% / 100%** (400 unseen documents) |
| Decision matches the expected label | **99.4%** (1,987 / 2,000) |
| Risky documents stopped (rejected or escalated) | **100%** (0 of 925 wrongly approved; 4 before the field-level work) |
| Valid documents wrongly rejected | **2** (11 before the amount rules below) |
| Clean documents handled automatically | **99.0%** |
| PDF / DOCX decisions | **100% / 100%** |
| Scanned images (Tesseract OCR) | **98.0%** (652 / 665); 96.5% before the leave-balance fix, 88.7% before OCR pre-processing, 93.4% before the robustness work, 94.1% before the field-level work |

The dataset is template-generated, so these numbers are optimistic; see the next table for unfamiliar documents.

**Reading the result files.** In `dataset/processed/workflow_evaluation.csv` and `realworld_evaluation.csv`,
`expected_decision` is the dataset's own label, and for e-mails that is ROUTE or ARCHIVE. Lexora handles such an
e-mail automatically: status APPROVED, routed to a team or filed. So **e-mail ROUTE / ARCHIVE = APPROVE**. The
`expected_lexora` column has the label in Lexora's terms, and `correct` compares it with `pred_decision`; the
percentages above count `correct`. Comparing `expected_decision` with `pred_decision` directly gives 85.4%,
because the 269 routed or archived e-mails then look wrong although they were handled correctly.

**OCR pre-processing.** Each scan can be read twice: once as before, and once after deskewing, upscaling and
removing table ruling lines (`app/utils/image_preprocess.py`). Since the speed work, the second reading runs only
when the first is missing a field the decision needs (see *Processing speed*). Lexora keeps the reading from which more key
fields can be extracted, and keeps the original reading on a tie. On all 665 scans this moved correct decisions
from 88.7% to 93.4%, and wrongly approved risky scans from 6 to 5. A single pre-processed reading on its own
made things worse (it turned thin commas into dots in amounts); that is why both readings are kept.
Per-document results: `dataset/processed/ocr_eval_before.csv` and `ocr_eval_after.csv`.

### Field by field

Decisions can be right by luck (a misread amount that is still under the limit), so every field Lexora reads is
also compared with the dataset's ground truth (`dataset/raw/<type>/<type>_ground_truth.csv`). The document's true
type is given, so this measures reading only. `python -m app.ml.evaluate_fields`

| | PDF + DOCX (1,335) | Scans (665) |
|---|---|---|
| All fields | 100% | 94.1% |
| **Fields the decision rules use** | **100%** | **97.9%** |
| Values read where the document has none | 0 | **0** |
| Supplier GSTIN (scans) | 100% | 88.0% (62.4% before) |
| Leave balance (scans) | 100% | 91.0%: 9 unread, 3 wrong, none of which changes the decision (85.7% before the leave-balance fix) |
| Invoice subtotal / GST / grand total (scans) | 100% | 99.2% / 97.7% / 98.5% (about 95% before); 1 amount read more than 5x too small (was 15) |

On scans, none of the remaining errors in decision fields invents a value: reading a PO number, GSTIN or sign-off that is not there is the
error that would let a risky document through. Fields only shown to people (names, subjects, attachments) are
lower on scans, which affects display, not decisions. Fields only shown to people are lower on scans than in earlier versions (all fields 94.1%, was 95.4%; e-mail attachments 72%): since the speed work the second, pre-processed OCR reading runs only when a field the decision needs is missing, so display-only fields (names, subjects, report period) no longer get it. Decision fields are unchanged at 97.9%.

**Leave-balance fix (last change before the code freeze).** The balance table on scanned leave forms was
the largest single cause of wrong scan decisions (15 of 23). The reader now accepts a section title with OCR specks
("BALANCE ; ."), a missing DECLARATION heading after the table, and a 0 read as "()", "t)" or "(0"; the
entitled - availed = balance check still has to hold, and a row that does not add up is still left unread. One more
case is accepted: entitled lost its first digit ("1 5 6" for 11 5 6), so the balance cell is used as read. This was
tuned on the template scans, so the 98.0% is a development number; the hand-made and held-out sets did not change
(95.0% and 92.5%), and no document that was decided correctly before is decided wrongly now.
Per-field tables: `dataset/processed/field_accuracy_{digital,scans}.json`; every wrong field: `field_errors_*.csv`.

What the field-level check found and changed (`app/utils/field_extractor.py`, tests in `tests/test_robustness.py`):

| Problem (found on) | Fix |
|---|---|
| GSTIN letter/digit slips: `O7LMUFQI763Q1ZW`, a space inside (scans) | Repair by position: a GSTIN has fixed digit and letter places. The dataset's check characters are random, so the check digit is not used; real GSTINs have one. |
| Leave balance: OCR noise made it read 5 instead of 3 (scans) | A balance is used only if entitled - availed = balance adds up. If a cell was lost, it is used only when both possible readings give the same decision; otherwise it stays unread and a person decides. A balance read too high would approve leave the employee does not have. |
| Blank sign-off run into the next line, "Date of Submission" taken as the reviewer (scans) | A "name" starting with another field's label counts as blank. This was letting reports without a sign-off through. |
| Blank signature read as "ste:" (scans) | A name ends where the next field starts; nothing left = not signed. |
| Contract amount broken by OCR ("Rs. 4,91 600.00" read as Rs 491) (scans) | Amounts with broken digit groups are left unread, so the contract is escalated instead of a Rs 59 lakh contract looking small. |
| Invoice amounts with swapped separators: "1,27.910.00" read as Rs 127.91, "2.22.400.00" as 2.22 (scans) | `parse_amount`: the last separator before one or two final digits is the decimal point; every other one must split the digits into valid Indian or Western groups. "60,09", "2,29,6", "4,05,330000" are left unread. Before, these were caught only because the totals stopped adding up, which **rejected** valid invoices; if OCR had damaged all three amounts the same way, a Rs 2.6 lakh invoice would have looked like Rs 2.62 and been approved. |
| A damaged subtotal took the IGST amount from the next line (scans) | The next line is read only when the label's own line has no number at all (the PDF layout). |
| One unreadable GST line: the readable lines were added up, so the totals did not match and a valid invoice was rejected (scans) | Any unreadable GST line makes the GST unknown; the invoice is escalated. |
| "Rs," with a comma not recognised, so GST was missing (scans) | `Rs.`, `Rs,` and `Rs` are all accepted. |
| "Seller GSTIN" matched as a GST line, so the amount on the next line was counted as tax | GST lines must be the word GST/IGST/CGST/SGST/UTGST, not GSTIN. Never hit in the dataset (no amount follows the GSTIN line), found by a test. |
| An unreadable contract value counted as 0, so the value limit was never checked | An unreadable value is None and the contract is escalated ("Could not read the contract value"). |
| "-Rs. 2,675.00" read as positive (PDF) | The minus sign is kept. |
| Liability sentence wrapped over two lines (PDF) | The next line is joined. |

Two "errors" were the truth file's: a blank sign-off is stored as `____________`, and contracts with the
"missing termination clause" anomaly still list a notice period that the document does not contain. The evaluator
handles both (see its docstring).

These are template documents, so field accuracy on unfamiliar paperwork will be lower. The hand-made sets have no
per-field truth yet; their decision results are unchanged by this work (development 95.0%, held-out 92.5%,
0 risky approved).

### On unfamiliar, messy documents

Two sets of 40 documents each, written to look like real paperwork rather than the training templates:
other layouts and label wording ("GSTIN/UIN", "Buyer's Order No.", "Total Invoice Value", "Reviewer sign-off"),
typos, letter- and e-mail-style leave requests, forwarded e-mails, Tanglish, crooked scans and phone photos.

- **Development set** (`dataset/realworld/make_handmade.py`): used to find weaknesses and check fixes.
- **Held-out set** (`dataset/realworld/make_holdout.py`): written *before* the fixes with different companies,
  people and wording, and never used to tune anything. It was evaluated once after the fixes, and that is the
  number to quote.

| Measure | Development set (40) | Held-out set (40) |
|---|---|---|
| Decision correct, before | 75.0% | 57.5% |
| **Decision correct, after** | **95.0%** | **92.5%** |
| Document type correct | 97.5% | 97.5% |
| Risky documents wrongly approved | 0 of 24 | 0 of 23 |
| Clean documents handled automatically, after | 93.8% | 82.4% |

Since the retraining gate (see *Learning from reviewers*) uses both sets as a "must not get worse" barrier, the
held-out set is no longer fully unseen; the third set (`dataset/realworld/final/`) takes over that role.

The held-out "before" figure (57.5%) is lower than the development one (75%): the first set had already
flattered the system, which is why a second set was needed. Every remaining mistake is a safe one (sent to a
person instead of approved or rejected). Held-out mistakes, left unfixed on purpose: a newsletter and an e-mail-style
leave request the classifier was not sure enough about, and a "Regional Sales Review" whose report type is not one
of the seven known ones. Both sets were written by the project team, so they are not a substitute for real
documents (see *Adding your own real documents*).

What changed (all in `backend/app`):

1. **Field reading for real-world wording** (`utils/field_extractor.py`): label variants, a value in a second
   column on the same line, more date formats (12.02.2025, 03-Mar-2025), amounts without "Rs.", a GSTIN on the
   letterhead (never the buyer's), prose leave requests ("grant me casual leave for 2 days ... my balance is 6
   days"), termination notice in months, signatures sharing a line, and a sign-off line that says "pending" or is
   blank (now rejected as "sign-off missing" instead of escalated as "unreadable"). A labelled ID only counts if it
   looks like one, so an empty "PO Number:" on a scan is not filled with the next line.
2. **Classifier trained with augmentation** (`ml/augment.py`, `ml/train_model.py --augment 2`): two noisy copies
   of each training document (other label wording, ~35% of lines dropped, a block moved, typos, case changes).
   Accuracy on the untouched test split stays 100%; on the development set the share of documents above the 75%
   confidence bar went from 34/40 to 39/40, with none confidently wrong.
3. **Model missing = a person decides** (`ml/predict.py`, `agents/decision_agent.py`): if the trained model files
   are missing, corrupted or not a fitted model, the classifier is marked unavailable and documents are typed by
   keywords (scores reach 0.99). That guess is capped below the "rules may decide" bar, and the Decision Agent
   escalates every such document as its last step, whatever the rules said (approve, reject or route), with the
   reason "Automatic classification is unavailable". The cause goes to the server log only; the admin dashboard
   shows a warning. Tests: `tests/test_robustness.py` (missing, corrupted, incompatible files, every decision path)
   and `tests/test_enhancements.py` (an upload through the API).
4. **Out-of-scope check** (`ml/predict.py`): the share of a document's words the model has seen. Training
   documents are at 73% or more; a recipe, a résumé, a question paper and a train ticket are at 5–31%. Below 40%
   the model's confidence is not trusted and a person classifies the document. This was added because
   augmentation alone made the model 96% sure that a recipe was a leave request ("curry leaves" -> "leave").
5. Two existing bugs found by the new tests: a negative variance ("-18%") was read as positive, and a leave type
   written in lower case ("sick leave") did not match the rules, so the medical-certificate check was skipped.

Tests: `tests/test_robustness.py`. Per-document results: `dataset/processed/realworld_evaluation.csv`.
Run it yourself: `python -m app.ml.evaluate_realworld` (details below).

## Quick start (local)

**One command** (Windows, macOS or Linux), from the `lexora` folder: `python app.py`, or double-click
`start.bat` on Windows. It creates `backend/.venv` and installs the packages (first run only), writes
`backend/.env` with a random `JWT_SECRET`, builds the frontend once (needs Node.js), migrates the database and
starts everything at http://127.0.0.1:8000 in one window. Later runs skip the finished steps; it rebuilds the
frontend when its source changed (`python app.py --rebuild` forces it). Create the first administrator once with
`backend\.venv\Scripts\python -m app.cli create-admin --role senior_admin` (from `backend`).

The manual steps, for development with live reload:

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm                # optional: better entity extraction
cp .env.example .env                                   # edit JWT_SECRET at least
python -m app.cli migrate                              # creates backend/var/lexora.db at the latest schema
python -m app.cli create-admin --email you@company.in --name "Your Name" --role senior_admin   # prompts for a password
pytest -v                                              # run this first: API, security and data-integrity suites
python run.py                                          # API on http://127.0.0.1:8000

# 2. Frontend (second terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:5173 (proxies /api to :8000)
```

Open http://localhost:5173 for the homepage. Everyone signs in at `/login` (new employees can sign up at `/signup`); the account's role decides whether the admin or employee dashboard opens.

On Windows with Smart App Control, `python run.py` avoids compiled helpers (`httptools`, `watchfiles`) that Windows may block; `python app.py` starts the server through `run.py` too, so the same applies. If SQLAlchemy itself is blocked, reinstall it without compiled extensions: `set DISABLE_SQLALCHEMY_CEXT=1` then `python -m pip install --no-binary sqlalchemy --force-reinstall sqlalchemy` (`python app.py` does this by itself when it creates the venv on Windows).

Lexora starts with an **empty database**. No sample users or documents are created unless you ask:
`python -m app.cli seed-demo --password "Choose@Something1"` adds demo departments and two employee accounts
(`jaya@lexora-demo.in`, `subhiksha@lexora-demo.in`). Use it only on a development machine.

To show *Process sample files* on the admin desk, copy the dataset into `dataset/raw/` and turn on
**Settings → Policy → Features**.

## Database

The core tables below, plus the model, training and approval-rule tables (21 in all), with primary keys, foreign keys with explicit `ON DELETE` rules, CHECK constraints
for every enum and range, unique constraints and indexes on the columns used for filtering and joins.

| Table | Holds | Key integrity rules |
|---|---|---|
| `departments` | Organisation units | unique name; can't be deleted while users belong to it |
| `users` | Accounts | unique lower-case email; role ∈ {employee, manager, admin, senior_admin}; department `SET NULL` |
| `user_sessions` | One row per signed-in device | refresh token stored as SHA-256 only; revocation reason and time |
| `login_history` | Every sign-in attempt, success or failure | portal check; indexed by user and time |
| `password_reset_tokens` | Reset links | stored hashed, single use, expiring |
| `documents` | Uploaded files and outcome | soft delete; optimistic locking (`version_id`); owner `RESTRICT`; unique storage key; SHA-256 indexed for duplicates |
| `workflow_runs` | One pipeline execution | class scores, entities, field completeness |
| `agent_logs` | Each agent step | duration, success, output |
| `document_findings` | Decision reasons and risk flags | unique (document, kind, position) |
| `approvals` | Human decisions | decision check; reviewer `RESTRICT` |
| `notifications` | In-app messages | level check; unread index |
| `chat_messages` | Chatbot conversation | per user |
| `audit_logs` | Who did what, from where | IP, user agent, request ID; indexed by entity |
| `app_settings` | The live policy (thresholds, limits, feature switches) | versioned; every change audited |
| `approval_amount_tiers` | Amount bands and who approves each | level check; indexed by time |
| `partner_rules` | Vendor/partner limits, matched by GSTIN or code | unique partner code |
| `department_rules` | Per-department limits | one per department, `CASCADE` with it |
| `doctype_rules` | Per-type handling (rules or always a person) | one per document type |

Migration `0005_approval_rules` adds the manager and senior administrator roles, `documents.required_role`
and the four rule tables. It only adds: no existing row is deleted or rewritten. On SQLite, adding a constraint
means copying a table, so the migration runs with foreign keys switched off (otherwise copying `users` could
cascade into documents), refuses to run if they are on, and checks every foreign key afterwards.
Take a backup first anyway: `python -m app.cli backup`, then `python -m app.cli migrate`.

Schema changes go through **Alembic** (`backend/migrations`). The server applies pending migrations on
start-up when `AUTO_MIGRATE=true`; in production you can turn that off and run `python -m app.cli migrate`
in the release step. `tests/test_data_integrity.py` fails if the models and migrations ever drift apart.

Deletes are safe by default. Removing a document moves it to the **Trash** (admins can restore it).
Only *Delete permanently* from the Trash removes the row and the stored file. Two reviewers acting on the
same document get a clear "changed by someone else" message instead of overwriting each other.

Backups: `python -m app.cli backup` writes a consistent copy using SQLite's online backup API.

### Moving to PostgreSQL
1. Create a database and set `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/lexora`.
2. Run `python -m app.cli migrate`.
3. To bring existing data over, use any table copier (for example `pgloader sqlite:///.../lexora.db postgresql://...`) after the migration has created the schema.

The code needs no other change: JSON columns become `JSONB`, timestamps stay timezone-aware and constraint names follow one naming convention.
SQLite-only settings (PRAGMAs) are applied only when the URL is SQLite. `docker compose --profile postgres up` runs Lexora against PostgreSQL.

## Security model

- **Passwords**: Argon2id. Minimum 8 characters with letters and digits. Never logged or returned.
- **Tokens**: a 15-minute access token kept in memory by the browser (not localStorage), plus a rotating refresh token in an
  httpOnly, SameSite cookie scoped to `/api/auth`. Reusing an old refresh token is rejected.
  Refresh and logout require the `X-Lexora-Client` header (CSRF guard).
- **Sessions**: stored server-side. Signing out, changing or resetting a password, a role change or deactivation ends sessions immediately.
  Users can sign out individual devices under **Settings → Security**.
- **Access control**: see *Roles and approval levels* below. Employees see only their own documents.
  Users, departments, policy, approval rules, trash and the audit log are for administrators only. The last active administrator can't be demoted or deactivated.
- **Abuse protection**: lockout after N failed attempts on one account (policy), plus per-IP limits on sign-in
  (10 a minute), sign-up (5 per 10 minutes), forgot-password (5 per 15 minutes) and reset (10 per 15 minutes),
  answered with HTTP 429 and `Retry-After`. Forged `X-Forwarded-For` headers are ignored unless
  `TRUST_PROXY_HEADERS=true` (set in the Docker image, for Render). Responses don't reveal whether an email exists.
- **Validation**: Pydantic schemas on every request, file type checked by signature (not extension), size limits, sort fields whitelisted.
- **Audit**: sign-ins, uploads, views, downloads, exports, reviews, user and policy changes, denied requests and server errors are written to `audit_logs`.
  Each entry records the request ID that also appears in the logs and the `X-Request-ID` header.
- **Production guard**: the app refuses to start with `ENVIRONMENT=production` and a weak `JWT_SECRET` or non-secure cookies.

## Roles and approval levels

| Role | Sees | Decides | Administers |
|---|---|---|---|
| Employee | own documents | nothing | own account |
| Manager | own documents and their department's | escalated documents of their department that need a **manager**, never their own | nothing |
| Administrator | everything | documents up to the **administrator** level | users, policy, rules, model |
| Senior administrator | everything | every level, including the highest | as administrator, plus granting the senior administrator role and managing senior administrator accounts |

Every escalated document records the level it needs (`required_role`). The server checks it on every approval:
a reviewer below the level gets HTTP 403 (`approval_level`) and never sees the document in the queue. Documents
escalated before this version need an administrator.

## Approval rules (Settings → Approval rules)

Rules decide **who** approves; they never approve anything themselves. After the business rules and the risk
check have decided, a rule can only send the document to a person, or raise the level it needs. A confident
classification therefore never approves a document a rule sent to a person.

- **Amount tiers**: bands of invoice/contract amounts. A band either lets the document be decided automatically
  (if every other rule passes) or names the level that approves it. Three example bands ship (below Rs 10,000
  automatic; Rs 10,000 to 50,000 a manager; above Rs 50,000 a senior administrator). They are **off** until
  *Policy → Automatic decisions → Use the amount tiers* is switched on.
- **Vendors and partners**: matched by GSTIN or partner code in the document; above the limit, the chosen level decides.
- **Departments**: a limit for documents uploaded by people in a department.
- **Document types**: business rules, or *always needs a person* (for example, every contract).
- **Policy switches**: automatic approval on/off, automatic rejection on/off (when off, a person confirms each
  rejection), mandatory review of everything, the default review level, notification choices, the largest file
  and the accepted formats.

A rule cannot require a level nobody active holds (the save is refused with the reason). Rules can be edited,
turned off and on, removed or reset to the examples, and the whole policy can be reset to its defaults; both
ask for confirmation. **Change history** (same tab) lists every change: the administrator, the time, and each
value before and after. The level used is the highest a matching rule names; when the business rules themselves
escalated a document (unclear, risky), it never goes below the default review level.

## Administrator accounts

There is no built-in administrator and no shared default password. Accounts are created on the server console
(whoever can run these already controls the server and its database):

```bash
python -m app.cli create-admin --role senior_admin   # first account: asks for email, name and the password twice
python -m app.cli create-admin                       # another administrator
python -m app.cli list-admins                        # emails, roles and status (never passwords)
python -m app.cli reset-password --email you@company.in   # forgotten password: asks for a new one twice
```

`create-admin` refuses an email that already exists: an account is never silently replaced; it tells you to use
`reset-password` instead. `reset-password` refuses unknown emails, stores only the Argon2id hash, signs the
account out everywhere and writes the change to the audit log. Signed-in users change their own password and
see their email under **Settings → Account**; an administrator can set a new password for a user under
**Settings → Users**, and only a senior administrator can do that for a senior administrator.
`BOOTSTRAP_ADMIN_*` in `.env` still creates the very first account on an empty database, if set.

## Processing speed

Measured, not estimated. Before this version every one of the six stages waited `STEP_DELAY=0.35` s so the
pipeline animation was visible: 2.1 s of waiting per document, against about 10 ms of real work for a
text PDF or Word file. The default is now `STEP_DELAY=0` (set it to 0.35 again for a slow-motion demo).

Scans: OCR reads each page once; the second, pre-processed reading (about 1 s a page) now runs only when the
first reading is missing a field the decision needs (a key field, the vendor GSTIN, the contract value, a
leave balance). On 60 random scans from the dataset it was skipped for 77% of them, and the average OCR time
fell from 1.89 s to 0.97 s per scan. On all 665 scans the decision accuracy was 96.7% (643/665) with the
rule, against 96.5% (642/665) with two readings every time, and no risky document was approved in either
(both before the leave-balance fix, which brought it to 98.0%).
(A first version that skipped whenever the key fields were found lost 1.2 points on leave forms; it was not kept.)

What you wait for on screen is mostly the page's refresh, not the agents. While a document is processing, the
dashboards and the document panel check every 0.5 s (was 0.9-1.2 s), and an upload starts the fast checking at once
instead of after the slow 5 s idle check that was already waiting. spaCy and the Tesseract engine are loaded in the
background when the server starts, so the first document after a start does not pay for them. (These front-end
changes are not reflected in the timings above, which are server-side.)

On a Windows laptop, three things made scans slow and are now handled without changing any result: spaCy was
imported for every first document even when its optional model is not installed (now skipped, which saved about
30 seconds on the first document after a start); Tesseract's language data loaded on the first real scan (now read
once at start-up); and Tesseract's OpenMP threads busy-wait on many laptops (now one thread per reading;
the OCR text was checked to be byte-for-byte the same on 70 scans).

The classifier is loaded once per process. Each stage's time is logged (`agent_logs.duration_ms`); the admin
dashboard's **Processing performance** panel shows the average and the slowest 5% per stage and per
document, so changes can be compared on your own machine and documents.

A document that failed to process, or that has been stuck for over 10 minutes, can be sent through again
(**Try again** on its page, or `POST /api/documents/{id}/retry`, owner or administrator). The same document gets
a new run; no copy is made, and a document a person has already decided is never re-run.
When the server starts, documents a stop or crash left Pending or Processing are marked and processed again
automatically (`RESUME_ON_START=true`, the default; it assumes one server process, as in the Docker image).

## Screens added for the final version

- **Document preview:** the document panel shows the uploaded PDF (browser viewer) or PNG/JPG scan; Word files
  show their extracted text. The file is fetched with the user's own token, so the usual permission check applies.
- **Export:** CSV, Excel (.xlsx) or a PDF report of the documents the current filters show (Documents and Reports
  pages). Built with the standard library only; no new packages.
- **E-mail notices:** see `EMAIL_PROVIDER` under *Configuration* (Brevo or Resend over HTTPS, or SMTP). Without a provider nothing is sent.
- **Dark theme:** the moon button in the top bar, or Settings → Account → Appearance (White / Dark); remembered in
  the browser.
- **Assistant in Tamil and English, with voice:** an EN / தமிழ் switch in the assistant (also in Settings →
  Appearance). Questions can be typed or spoken in either language (the microphone button; Chrome or Edge, whose
  speech service does the recognition). In Tamil mode the assistant's own sentences are shown in Tamil; a rule's
  reason and a reviewer's note stay in their recorded English wording. The speaker button reads answers aloud with
  the computer's voice for that language (Edge has a Tamil voice; Chrome on Windows usually does not). Tamil is
  handled by a word list in `app/services/assistant/tamil.py`; nothing is sent to a translation service.
- **Landing page intro and results band:** on the first visit in a session, the letters of LEXORA are drawn by
  blue and amber light streaks with sparks, then the page opens (about 2.6 s; any click or key skips it; never with
  reduced motion). Below the hero, four measured results count up from zero when scrolled into view: 99.4% decisions
  correct, 98.0% on scans, 0 risky documents auto-approved, 6 agents. They are the frozen evaluation numbers, not
  marketing figures.
- **Time questions in the assistant:** "what did I upload today?", "my last week documents", "how many invoices
  were rejected this month?", "last 7 days summary", including Tamil and Tanglish phrases.

None of these touches extraction, classification, the rules or the thresholds, so the frozen evaluation results
are unaffected.

## Assistant (chatbot)

Two engines, both read-only and both limited to the documents the signed-in user may see
(employees: their own; managers: also their department's; administrators: everything):

1. **Language model with retrieval (RAG).** The question is matched against the user's permitted documents:
   references named in the question first, then **semantic search** (embeddings from Ollama's
   `nomic-embed-text`, stored in the `document_embeddings` table, migration `0003`) or, if embeddings are off or
   unreachable, TF-IDF keyword search. Filtering by permission happens *before* search, so another user's
   document can never be retrieved. Up to five documents, the user's totals and the live approval policy are
   given to the model, which answers in plain language and cites references
   like `[INV-2025-10012]`. The cited documents appear as source cards. It answers in the user's language,
   Tanglish included.
2. **Rule-based engine.** Pattern matching over the same records. It answers whenever the model is off, not
   running, slow (60 s timeout) or returns an unusable reply. It understands greetings ("Hi" → "Hello! How can
   I help you today?"), thanks, a document's status or reasons, pending / approved / rejected / in-progress lists
   and counts, recently uploaded documents, documents awaiting *your* approval (reviewers: only those at their
   level), a summary, and follow-ups such as "why was this document escalated?" about the document discussed
   last. Close misspellings ("pendng", "aproved") are read as the word. Anything else gets a short fallback
   with suggestion buttons. Managers' answers cover their own and their department's documents.

The same message sent twice within 5 seconds (a double click) is answered once and stored once; the chat
panel also blocks a second send while a reply is pending, and shows a typing indicator meanwhile.

Safety: the model has no tools and cannot change data. Requests such as "approve INV-…" are answered by the
rules without calling the model. A reply that claims an action ("I have approved…") is discarded.
**Every figure is checked before it is shown** (`app/services/assistant/grounding.py`): each amount, date,
count, percentage and `[reference]` in the reply must appear in the context the model was given or in the
question. "Rs. 9,13,367" may be written as "9.13 lakh" (0.5% rounding allowed) and a date in another format,
but a transposed amount, a moved date, an invented reference or an invented count discards the reply, and the
rule-based engine answers instead. Earlier chat turns are not evidence, so a wrong figure cannot be repeated.
Limits: the check is per figure, not per claim. A number that is in the context but attached to the wrong thing
passes: with "APPROVED: 7, ESCALATED: 5" in the context, "7 documents are escalated" is not caught, because 7
is there. Numbers written as words ("nine lakh") are not checked either. Checking claims would need the model
to answer in a fixed structure (e.g. JSON with one field per fact) so each value can be compared with its own
field; that is a larger change and is not done. Some correct replies are discarded too (for example when the model
adds up figures itself), which costs only a plainer answer; the log line "Assistant fell back to the
rule-based engine: reply has figures not in the documents: …" shows how often. Document text
is passed as quoted data with an instruction to ignore commands inside it. Each answer is stored with the engine
that wrote it (`chat_messages.engine`, migration `0002`). The chat panel labels answers "AI answer" or
"Rule-based answer". Tests: `tests/test_assistant.py`, which uses a stand-in model, so no Ollama is needed to run it.

**Turning on the language model (Windows)**
1. Install Ollama from https://ollama.com/download and open it once.
2. Download a model: `ollama pull llama3.2:3b` (about 2 GB; on a laptop with 8 GB RAM or less, use `llama3.2:1b`).
3. In `backend/.env` set `LLM_PROVIDER=ollama` (and `OLLAMA_MODEL=llama3.2:1b` if you chose the smaller one).
4. For semantic search: `ollama pull nomic-embed-text` (about 270 MB), set `EMBED_PROVIDER=ollama`, then index
   documents already in the database once: `python -m app.cli embed`. New documents are indexed automatically
   when the workflow finishes; a changed document is re-indexed (content hash).
5. Restart the backend. The chat header shows "AI model: llama3.2:3b, semantic search"; if Ollama is closed it
   shows "Rule-based mode" and keeps working.

On a laptop without a GPU (for example 16 GB RAM, Core 5 / i5), `llama3.2:3b` answers in roughly 5–20 seconds.

**Hosted alternative (Groq).** For a deployed demo without Ollama, set `LLM_PROVIDER=openai`,
`LLM_BASE_URL=https://api.groq.com/openai/v1`, `LLM_API_KEY=<your key>` and `LLM_MODEL=llama-3.1-8b-instant`.
Any OpenAI-compatible service works. Document excerpts are then sent to that provider, so use it only with
demo data, never with real company documents.

## Learning from reviewers (Settings -> Model)

Lexora's classifier learns only the document **type**. Approve and reject come from the policy rules, so a
reviewer approving something the rules stopped is a policy question, not training data.

```
review dialog: reviewer corrects the type  -> "correction"   ─┐
               reviewer keeps an unsure type -> "confirmation" ─┤ training queue (pending)
                                                               │  another admin accepts / rejects
                                         accepted examples ────┘
   [Retrain] -> separate process -> candidate version in DATA_DIR/models/<tag>/ -> gate report
   admin reads the report -> [Activate]  (refused unless every gate check passed)
   any earlier version that passed (and v0-baseline, the shipped model) can be re-activated = rollback
```

| Safeguard | How |
|---|---|
| No silent change | Retrain never activates; activation is a separate admin action, audited (`model.activate` / `model.rollback`). |
| Two people per label | The admin who accepts an example must not be the one who proposed it. For a single-admin demo it can be switched off in Policy; a self-accept is then stored as `self_accepted` and audited as `training.example.self_accepted`. |
| Confirmations only where they mean something | Only for predictions in the medium band (45-75%). Below it the type was a guess, and leaving the dropdown unchanged is not evidence. |
| Gate (`app/ml/gate.py`) | Against the live model: (1) the same 400 unseen test documents, at most 0.5 points lower; (2) 20% of the accepted examples held back from training (fixed per example), not lower, if there are at least 5; (3) both hand-made sets through the full decision path: decisions and types not worse, no more risky documents approved; (4) seven off-topic texts: no more of them classified confidently. Plus, for information: which evaluation documents would change type. |
| Selection bias | Confirmations come only from unsure documents, and nobody reviews auto-approved ones. Examples are a capped addition: each counts twice, but one type's examples may weigh at most 25% of that type's base documents. The report shows the mix. |
| Suspicious labels | Examples that contradict a 90%+ confident prediction of the live model are listed in the report for a second look. |
| Rollback | Every version keeps its files; the live one is a pointer (`DATA_DIR/models/active.json`) replaced atomically (`os.replace`). Workers re-read it every 5 seconds. |
| Separate process | Retrain runs `python -m app.ml.retrain --version-id N` as a child process, so the API keeps answering. One training at a time; a run that does not finish in 30 minutes is marked as an error. |

**Tested against poisoning** (simulation: base data plus fake accepted examples):
- 150 invoices relabelled "email": the candidate approves a risky document in the development set, so the gate fails.
- 23 randomly wrong labels: the gate passes. The cap keeps them from changing anything, and "what changes" shows
  that the version would make no difference.
- The held-back check *alone* would have rewarded the 150-example poison (2.6% vs 0%). It measures agreement with
  the reviewers, which means something only if they are right. That is why it is one check among several and the
  hand-made sets act as a fixed barrier.

**Adaptive overfitting.** The gate uses the two hand-made sets only as "must not get worse", never to tune. But an
admin who keeps retraining until the gate passes is selecting on those sets, so over time they stop being unseen.
Report results on the **third set** (`source=final` in `dataset/realworld/labels.csv`, see
`dataset/realworld/final/README.md`), which the gate never reads. It should be written by someone who did not
write the extractors or the other two sets.

**Privacy.** An example stores a copy of the document text, with e-mail addresses, phone numbers, PAN, Aadhaar and
long account numbers masked (names are not). The text is deleted when the example is rejected, after the retention
period (Policy, default 180 days, also enforced at the start of every retrain), and with the document when it is
purged. A trained model does not contain the texts, but its vocabulary can contain words from them (for example
a vendor's name), so treat model files as internal data.

**Security.** Model files are pickles, and loading a pickle runs code. Only the retrain process writes to
`DATA_DIR/models`. Tags are generated by the server and validated, a version directory must resolve inside that
folder, and no endpoint accepts a file or a path. The shipped baseline in `app/ml` is read-only in the Docker image.

**Deployment.** Versions live on the persistent disk (`DATA_DIR`, `/var/data` on Render), so a redeploy keeps them
while `app/ml` is reset to the baseline. The image includes the 2,000 base documents and the gate's cached
hand-made texts (`dataset/processed/gate_texts.json`; rebuild after editing the sets with
`python -m app.ml.retrain --build-gate-cache`).

Command line: `python -m app.ml.retrain` trains a candidate and prints the gate checks; activation stays in the UI.
Tests: `tests/test_learning.py` (queue, two-person rule, retention, retrain, activate, rollback, API) and
`tests/test_registry.py` (pointer, tag validation, class cap, hold-back split).

## Configuration

All settings come from environment variables (`backend/.env.example` lists them). The important ones:

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | development | `production` enables HSTS, hides API docs and enforces the guard above |
| `DATABASE_URL` | `sqlite:///backend/var/lexora.db` | any SQLAlchemy URL |
| `DATA_DIR` | `backend/var` | database, uploads, backups |
| `JWT_SECRET` | dev value | **set a random 32+ character value** |
| `COOKIE_SECURE` | false | true behind HTTPS |
| `BOOTSTRAP_ADMIN_EMAIL` / `_PASSWORD` / `_NAME` | empty | creates the first account on start-up if there are no users |
| `BOOTSTRAP_ADMIN_ROLE` | `senior_admin` | role of that first account (`admin` or `senior_admin`) |
| `EMAIL_PROVIDER` | `auto` | `auto` = Brevo if `BREVO_API_KEY` is set, else Resend if `RESEND_API_KEY`, else SMTP if `SMTP_HOST`; or `brevo` / `resend` / `smtp` / `none`. Used for password-reset links (development with no provider shows the link on screen instead) and, with `EMAIL_NOTIFICATIONS=true` (the default), a copy of each decision / review notice, sent in the background |
| `BREVO_API_KEY` / `RESEND_API_KEY` | empty | HTTP e-mail APIs (port 443), for hosts that block SMTP ports. Brevo can send from a verified single address such as a Gmail; Resend needs a domain you own |
| `EMAIL_FROM_ADDRESS` / `EMAIL_FROM_NAME` | empty / `Lexora` | the sender; falls back to `SMTP_FROM` |
| `SMTP_HOST` … | empty | SMTP server (works locally; blocked on free cloud hosts) |
| `LOG_FORMAT` | text | `json` for log aggregation |
| `LLM_PROVIDER` / `OLLAMA_MODEL` | none / llama3.2:3b | `ollama` (local) or `openai` (Groq etc.) turns on the language-model assistant |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | Groq / empty / llama-3.1-8b-instant | settings for `LLM_PROVIDER=openai` |
| `EMBED_PROVIDER` / `EMBED_MODEL` | none / nomic-embed-text | `ollama` turns on semantic search for the assistant |
| `OCR_ENHANCE` | true | second, pre-processed OCR reading for scans |
| `RATE_LIMIT_ENABLED` / `TRUST_PROXY_HEADERS` | true / false | per-IP throttling; trust the proxy's client address |
| `STEP_DELAY` | 0 | optional pause per agent for a slow-motion demo of the live view (0.35 added 2.1 s to every document) |

Business thresholds (auto-approval limits, confidence bands, lockout rules and so on) are **not** environment variables.
They live in the database and are edited by administrators under **Settings → Policy**, taking effect on the next document.

## How a document flows
```
Upload ─► Ingestion ─► Extraction ─► Classification ─► Decision ─► Escalation ─► Notification
          type, size,   PyMuPDF /      TF-IDF + LR       policy rules  least-busy     owner (and
          signature,    python-docx /  category +        + confidence  reviewer at    reviewer)
          SHA-256,      Tesseract;     confidence        + risk score  the required   notified
          duplicates    fields by      (no model:        + approval    level, SLA
                        pattern rules  a person decides)   rules       deadline
```
spaCy (optional) lists the names, organisations, amounts and dates it finds for display on the document page;
no decision uses them. Decisions use the fields read by the pattern rules in `utils/field_extractor.py`.
Statuses: `PENDING` → `UNDER_REVIEW` → `APPROVED` | `REJECTED` | `ESCALATED`. An escalated document becomes
`APPROVED` or `REJECTED` only through a reviewer, recorded in `approvals`.

| Type | Reject | Escalate |
|---|---|---|
| Invoice | total ≠ subtotal + GST; due date before invoice date | total above the auto-approval limit; no PO; no vendor GSTIN |
| Contract | not signed by both; end before start | unlimited liability; term or annual value above policy; no termination clause |
| Leave | days > balance | special leave types; sick leave over policy without certificate; back-dated; above the auto-approve days |
| Report | reviewer sign-off missing | variance or attrition above policy; high/critical incident; audit findings or reorders above policy |
| E-mail | – | legal notice, complaint, approval request |

## Dataset and model
```bash
cd backend
python -m app.ml.prepare_dataset      # dataset/raw -> dataset/processed/training_data.csv
python -m app.ml.train_model          # prints precision/recall/F1 and the confusion matrix, saves the model
python -m app.ml.evaluate_workflow    # end-to-end decision accuracy
python -m app.ml.evaluate_workflow --only-scans   # OCR quality on the 665 scanned images
python -m app.ml.evaluate_realworld   # development + held-out hand-made sets + your own real documents
                                      # per set: accuracy, precision/recall/F1 per class and confusion matrices
                                      # for type and decision; saved to dataset/processed/realworld_metrics.json
python -m app.ml.paper_analysis       # baselines, decision matrix and review load, threshold sweep, scan errors
                                      # -> docs/evaluation/paper_tables.md
python -m app.ml.evaluate_fields      # field-by-field accuracy against the dataset's ground truth
```

### Adding your own real documents
1. Put the files in `dataset/realworld/real/` (PDF, DOCX, PNG, JPG). Hide personal details if needed;
   phone photos of printed pages are fine.
2. Add one row per file to `dataset/realworld/labels.csv` with `source` = `real`:
   `real/electricity_bill.jpg,invoice,ESCALATE,real,jpg,no PO number`
   (`expected_decision` is what your policy should decide: APPROVE, REJECT, ESCALATE, or ROUTE / ARCHIVE for e-mails.)
3. Run `python -m app.ml.evaluate_realworld --source real`. Real, development and held-out results are printed
   separately.

## Testing

```bash
cd backend
python -m pytest -v                       # full suite: a throw-away database is created and deleted
python -m pytest tests/test_enhancements.py -v      # roles, approval rules, retry, chatbot, accounts
python -m pytest tests/test_robustness.py -v        # extraction, OCR slips, model failure, evaluation metrics
python -m pytest -k "unavailable or fallback" -v     # only the model-failure safety tests
```
The tests never touch `backend/var`: `tests/conftest.py` points `DATA_DIR` at a temporary folder, runs the
workflow synchronously and creates its own accounts. What each file covers:

| File | Covers |
|---|---|
| `test_agents.py` | file validation, decisions per type, confidence bands, policy changes |
| `test_api.py` | uploads (PDF, DOCX, scans), agent logs, duplicates, review, pagination, employee isolation, reports |
| `test_auth_security.py` | portals, refresh rotation, sign-up, lockout, password reset, rate limits, audit |
| `test_data_integrity.py` | constraints, foreign keys, soft delete / restore / purge, restarts, migrations match models |
| `test_enhancements.py` | roles and levels, approval rules, history, reset, retry, restart recovery, chatbot, accounts, model failure through the API |
| `test_routing.py` | approval rules in isolation |
| `test_robustness.py` | real-world wording, OCR repairs, amounts, model unavailable, evaluation metrics and exports |
| `test_assistant.py`, `test_grounding.py` | retrieval permissions, LLM fallback, figure-by-figure grounding |
| `test_learning.py`, `test_registry.py` | training queue, two-person rule, retrain gate, activation, rollback, poisoning |

Evaluation (not tests: they measure accuracy) is under *Dataset and model*.

On GitHub, `.github/workflows/tests.yml` runs the backend tests (with Tesseract installed) and the frontend
build on every push. Its result shows on the repository's Actions tab.

## API

FastAPI serves interactive documentation at **http://127.0.0.1:8000/docs** when `ENVIRONMENT` is not
`production` (it is switched off in production). Every endpoint except sign-in, sign-up, password reset and
health needs `Authorization: Bearer <access token>`; permissions are checked on the server.

| Area | Endpoints |
|---|---|
| Accounts | `POST /api/auth/login`, `/register`, `/refresh`, `/logout`, `/forgot-password`, `/reset-password`, `/change-password`; `GET /api/auth/me`, `/sessions`, `/login-history`, `/login-stats`, `/options`; `DELETE /api/auth/sessions/{id}` |
| Documents | `POST /api/documents/upload`; `GET /api/documents`, `/{id}`, `/{id}/file`; `POST /{id}/retry`, `/{id}/restore`, `/bulk/delete`; `DELETE /{id}`, `/{id}/purge` |
| Workflow | `GET /api/workflow/live`, `/meta`, `/queue`, `/{id}`; `POST /api/workflow/{id}/approve`, `/{id}/reject`, `/sample-files` |
| Reports | `GET /api/reports/summary`, `/activity`, `/audit`, `/export?format=csv\|xlsx\|pdf` |
| Notifications | `GET /api/notifications`; `POST /api/notifications/read-all`, `/{id}/read` |
| Assistant | `POST /api/chatbot/message`; `GET /api/chatbot/history`, `/engine` |
| Model | `GET /api/model/status`, `/versions`, `/versions/{id}`, `/examples`; `POST /api/model/retrain`, `/versions/{id}/activate`, `/examples/accept`, `/examples/{id}/accept`, `/examples/{id}/reject` |
| Administration | `GET/POST /api/users`, `GET/PATCH /api/users/{id}`, `PATCH /{id}/status`, `POST /{id}/reset-password`, `GET /{id}/sessions`; `GET/POST /api/departments`, `PATCH/DELETE /{id}`; `GET/PUT /api/settings/policy`, `POST /policy/reset`; `GET /api/settings/rules`, `POST /rules/reset`, `POST /rules/{kind}`, `PATCH/DELETE /rules/{kind}/{id}`; `GET /api/settings/history` |
| System | `GET /api/health` (database and classifier status) |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `pip.exe` or a `.pyd` file "blocked by an Application Control policy" (Windows) | Smart App Control. Use `python -m pip …`; for SQLAlchemy: `$env:DISABLE_SQLALCHEMY_CEXT="1"` then `python -m pip install --no-binary sqlalchemy --force-reinstall sqlalchemy` (`python app.py` does this when it creates the venv) |
| `No matching distribution found for numpy==2.5.5` | The venv uses Python 3.11 or older. Delete `.venv`, create it with `py -3.14 -m venv .venv` (3.12 or newer) |
| `No module named 'sqlalchemy'` although it was installed | Another environment is active (the prompt shows its name). `deactivate`, then `.venv\Scripts\activate` |
| http://127.0.0.1:8000 shows `{"detail":"Not Found"}` | The frontend is not built. `python app.py --rebuild`, or run `npm run dev` and open http://localhost:5173 |
| Sign-in says "The Lexora server is not responding" | The backend is not running, or crashed: check its window, start `python app.py` again |
| Password forgotten | `python -m app.cli reset-password --email you@company.in` (from `backend`) |
| Settings has no *Approval rules* or *Model* tab | An older version is running, or the browser cached it: start the latest folder, then Ctrl+Shift+R |
| Scans are not read (`tesseract is not installed`) | Install Tesseract OCR; on Windows set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `backend/.env` |
| Admin dashboard: "The trained classifier is not loaded" | `classifier.pkl` / `vectorizer.pkl` are missing or broken: restore them from the repository or activate a version under Administration → Model. Until then every document goes to a person |
| Docker build stops at `npm ci` | `frontend/package-lock.json` does not match `package.json`: run `npm install` in `frontend/` and commit the lock file |

## Deployment
- **Koyeb (free instance)**: create a Web Service from the GitHub repository with the *Dockerfile* builder, port
  8000, health check `/api/health`. Set the environment variables listed below in the Koyeb dashboard (never in the
  repository). The free instance has no persistent disk: the SQLite database and uploads reset when the instance
  restarts, and the account in `BOOTSTRAP_ADMIN_*` is created again on start-up. For data that survives, point
  `DATABASE_URL` at a free PostgreSQL database (e.g. Neon) as `postgresql+psycopg://USER:PASSWORD@HOST/DB?sslmode=require`.
- **Render**: `render.yaml` deploys the same Docker web service on the free plan (no persistent disk, same reset
  behaviour). `JWT_SECRET` is generated by Render (`generateValue: true`). Set `BOOTSTRAP_ADMIN_EMAIL`,
  `BOOTSTRAP_ADMIN_PASSWORD` and `BREVO_API_KEY` in the dashboard.
- **E-mail on free hosts**: free Render and Koyeb-type hosts block SMTP ports, so use `BREVO_API_KEY` (HTTPS).
  In Brevo, add and confirm `EMAIL_FROM_ADDRESS` under *Senders*; a Gmail sender may land in spam more often than
  a sender on your own domain.
- **Environment variables for a cloud deploy**: `ENVIRONMENT=production`, `JWT_SECRET` (48+ random characters),
  `COOKIE_SECURE=true`, `FRONTEND_URL` and `CORS_ORIGINS` (both = the public https URL), `BOOTSTRAP_ADMIN_EMAIL`,
  `BOOTSTRAP_ADMIN_PASSWORD`, `BREVO_API_KEY`, `EMAIL_FROM_ADDRESS`, optional `DATABASE_URL`.
- **Docker**: `docker build -t lexora . && docker run -p 8000:8000 -v lexora-data:/var/data -e JWT_SECRET=... -e COOKIE_SECURE=false -e ENVIRONMENT=staging lexora`
- **Health**: `GET /api/health` checks the database and returns 503 if it is unreachable.
- **Before the first push**, check that `frontend/package-lock.json` and `dataset/processed/training_data.csv`
  are committed (both are in the project). The image installs exactly the locked versions with `npm ci` and
  copies the training data for *Retrain*. The container starts as root only to give the `lexora` user the
  mounted `/var/data` disk, then runs the app as `lexora`. The image uses Python 3.13 (numpy 2.5
  needs 3.12 or newer). To check the image itself: `docker build -t lexora .` then
  `docker run --rm -e JWT_SECRET=test-secret-key-0123456789abcdef lexora python -m pytest -q -p no:cacheprovider` (the tests use
  their own temporary database).

## Scaling beyond one server
The current design is right for one server with SQLite: documents are processed in background threads of the
web process, and rate-limit counters are kept in memory. For several servers or workers:
move to PostgreSQL (`DATABASE_URL`), run document processing in a job queue (for example RQ or Celery with Redis)
instead of in-process background tasks, keep rate-limit counters in Redis, and then raise the number of web workers.
Restart recovery (`RESUME_ON_START`) also assumes one process: with several, a starting process could re-queue a
document another process is still working on, so switch it off once a job queue takes over.

## Project structure
```
backend/
  app/
    config.py            settings from the environment
    database/            base (types, mixins, naming), models, schemas, connection, migrate
    repositories/        data access: users, security, documents, activity (all queries live here)
    core/                errors, logging, middleware, rate limiting
    services/            auth, documents, reports, policy, chatbot, mail, training queue, model versions
    services/assistant/  language-model client (Ollama) and document retrieval for the chatbot
    agents/ workflow/    the six agents and the orchestrator
    api/                 FastAPI routers (auth, admin, documents, workflow, reports, notifications, chatbot, model)
    ml/                  dataset preparation, training, augmentation, evaluation, shipped model (v0-baseline),
                         registry (versions + pointer), retrain (separate process), gate
    cli.py               migrate | create-admin | list-admins | reset-password | seed-demo | backup | status
  migrations/            Alembic environment and versions
  tests/                 agents, API, auth & security, data integrity, assistant, grounding, robustness,
                         learning from reviewers, model registry
frontend/src/
  services/              API client (token refresh), auth and document services
  components/            DataTable, Dialog, Layout, Sidebar, drawers, upload zone, chat …
  pages/                 desks, documents (+ trash), workflow board, reports, activity, settings
dataset/realworld/       hand-made sets: development (make_handmade.py), held-out (make_holdout.py),
                         final/ (third set, written by a teammate, never used by the gate); real/ for yours
docs/architecture/       architecture notes and ER diagram
```

## License

MIT, see [LICENSE](LICENSE).
