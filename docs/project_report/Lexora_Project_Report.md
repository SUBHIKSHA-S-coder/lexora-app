# Interactive Multi-Agent Chatbot and Digital Board for Intelligent Workflow Automation

**Project 27ASPS016 · Lexora**
EGS Pillay Engineering College, batch 27AS029
Team: R J Jaya Dharshani, S Subhiksha · Guide: Dr. M. Priya

> Draft written from the repository (README, architecture document, source code and the result files in
> `dataset/processed/`). Replace bracketed items such as *[Figure: …]* and *[to be added]* before submission,
> and reorder chapters if the college template differs.

---

## Abstract

Organisations still route invoices, contracts, e-mails, leave applications and reports through people who
read, classify and approve each one by hand. This is slow, error-prone and gives managers little visibility
of where a document is. Lexora is a web application in which six cooperating software agents validate,
read, classify and check every uploaded document against the organisation's policy. Routine, low-risk
documents are approved or rejected automatically; uncertain, sensitive or high-value documents are sent to a
reviewer with the authority to decide them (manager, administrator or senior administrator). A read-only
chatbot answers questions about documents the user is permitted to see, and dashboards and a workflow board
show each document's live status. The classifier is TF-IDF with logistic regression; extraction uses
PyMuPDF, python-docx and Tesseract OCR; decisions come from configurable policy rules, never from a language
model. On 2,000 template-generated documents the system reached 99.4% correct decisions with 0 of 925 risky
documents approved. On two sets of 40 hand-made documents written to resemble real paperwork, it reached
95.0% and 92.5%, again with no risky document approved. Evaluation on real documents is the main remaining
step.

---

## 1. Introduction

### 1.1 Background
Document-centred processes (accounts payable, contract review, HR leave handling, management reporting)
follow fixed rules: an invoice needs a GST number and a purchase order, a leave request must not exceed the
balance, a contract above a value needs senior approval. When people apply these rules by hand, the work is
repetitive, slow when reviewers are busy, and inconsistent between reviewers.

### 1.2 Problem statement
1. Manual document processing causes delays and errors.
2. Document classification and approval are inefficient.
3. Workflow routing and escalation depend heavily on humans.
4. Organisations lack real-time workflow visibility.
5. No unified platform combines intelligent automation, chatbot interaction and a digital dashboard.

*[Replace with the exact wording from the approved synopsis if it differs.]*

### 1.3 Objectives
- Read and classify five document types (invoice, contract, e-mail, leave application, report) from PDF,
  Word and scanned images.
- Apply the organisation's policy automatically and decide routine cases without a person.
- Send uncertain or risky cases to a reviewer with the right authority, never approve them automatically.
- Show every document's progress and the reasons for each decision.
- Let users ask about their documents in plain language.
- Keep a complete, auditable record of every action.

### 1.4 Scope
Five document types, one organisation, four roles (employee, manager, administrator, senior administrator).
The agents are cooperating software components that apply rules and a classical machine-learning model; they
are not autonomous language-model agents. A language model, if configured, is used only to word chatbot answers.

---

## 2. Literature Survey

*[Add the papers your department requires; the entries below are the sources the design draws on.]*

- **Multi-agent systems.** Wooldridge [1] describes agents as components with a clear responsibility that
  cooperate through defined interfaces. Lexora follows this in the software-engineering sense: each agent has
  one job and passes a typed result to the next, coordinated by an orchestrator.
- **Text classification.** Sebastiani [2] surveys machine-learning approaches to text categorisation; TF-IDF
  term weighting [3] with a linear classifier remains a strong, explainable baseline for short business
  documents and needs little data and no GPU. scikit-learn [4] provides the implementation.
- **OCR.** Tesseract [5] is a widely used open-source OCR engine. Layout-aware models such as LayoutLM [6]
  read forms more accurately but need labelled training data and much more compute; they are future work here.
- **Workflow and process automation.** Process mining and workflow management [7] stress that automation must
  keep an event log so that each case can be traced; Lexora's audit trail and agent logs serve this role.
- **Language models and grounding.** Retrieval-augmented generation [8] answers from retrieved documents, and
  surveys of hallucination [9] show that generated text can state facts not in the sources. This is why
  Lexora's chatbot is read-only and checks every figure in a reply against the retrieved documents.
- **Security.** Passwords are hashed with Argon2 [10]; sessions use JSON Web Tokens [11] with short lifetimes
  and server-side revocation.

**Gap addressed.** Classifiers, OCR engines and chatbots are mature on their own; the contribution here is
combining them with explicit policy rules, authority levels and an audit trail, so that automation is used
only where it is safe and every decision can be explained.

---

## 3. System Design

### 3.1 Architecture
*[Figure: system architecture, from `docs/architecture/architecture.md`]*

- **Frontend:** React 19 (Vite), Tailwind CSS, Recharts. Served by the backend from the same origin.
- **Backend:** FastAPI with SQLAlchemy 2 and Alembic migrations; SQLite by default, PostgreSQL by changing
  one setting. Routers → services → repositories, so all SQL is in one layer.
- **Agents:** the workflow orchestrator runs six agents in order for every document.
- **Data:** uploaded files are stored under random keys; the database holds users, sessions, documents,
  agent runs and findings, approvals, notifications, chat, the audit trail, the policy and the approval rules
  (21 tables).

### 3.2 The six agents

| Agent | Responsibility |
|---|---|
| Ingestion | Checks the file: allowed format, real file type (not a renamed file), size, duplicate detection |
| Extraction | Reads text (PyMuPDF, python-docx; Tesseract OCR for scans, with an optional pre-processed second reading) and extracts fields such as GSTIN, PO number, amounts, dates, leave balance |
| Classification | Predicts the document type with a confidence; documents whose vocabulary the model has not seen are marked out of scope |
| Decision | Applies the business rules and a risk score, then the configurable approval rules; produces APPROVE, REJECT or ESCALATE with reasons |
| Escalation | Assigns an escalated document to the least-busy reviewer at the required authority level |
| Notification | Informs the uploader of the outcome and the reviewer of an assignment |

### 3.3 Decision logic
1. **Confidence bands:** at or above 0.75 the rules may decide; between 0.45 and 0.75 a person confirms;
   below 0.45 a person classifies.
2. **Business rules per type**, for example: invoice totals must add up and carry a supplier GSTIN and PO
   number, with automatic approval up to Rs 5,00,000; contracts above Rs 25,00,000 a year or 36 months need a
   person; leave up to 10 days within the balance is approved automatically.
3. **Risk score (0–100):** at 60 or above, a document is always escalated.
4. **Approval rules** (amount tiers, vendor/partner, department, document type), configured by administrators.
   They can only escalate a document or raise the level it needs; they never approve. A rejection stays a rejection.
5. **Required level:** the highest level any matching rule names. When the business rules themselves were
   doubtful, the default review level (administrator) is a floor.

### 3.4 Roles and authority

| Role | Sees | Decides |
|---|---|---|
| Employee | own documents | nothing |
| Manager | own and department's documents | manager-level documents of their department, never their own |
| Administrator | everything | up to administrator level; manages users, policy, rules, model |
| Senior administrator | everything | every level; also grants the senior administrator role and manages those accounts |

The server checks the level on every decision; a reviewer below it receives HTTP 403 and never sees the
document in their queue.

### 3.5 Data design
*[Figure: entity–relationship diagram, from `docs/architecture/architecture.md`]*
Foreign keys and check constraints are enforced; deletions of documents are soft (bin, restore, purge);
every schema change is an Alembic migration that adds without deleting existing records.

---

## 4. Implementation

### 4.1 Document processing
- Text PDFs and Word files are read directly (no OCR).
- Scans are read with Tesseract. A second reading after deskewing, upscaling and removing table lines runs
  only when the first reading lacks a field the decision needs; the better reading is kept.
- Field extraction handles Indian and Western digit grouping, GSTIN letter/digit confusion, label variants and
  prose leave requests. An unreadable value is left empty so the document goes to a person, rather than guessed.

### 4.2 Classifier
TF-IDF (word unigrams and bigrams, sublinear term frequency, up to 30,000 features) with logistic regression
(balanced class weights). Training data: 2,000 template-generated documents, 400 per type, split 80/20 with a
fixed seed, plus two noisy augmented copies per training document. An out-of-scope check distrusts the model
when under 40% of a document's words are in its vocabulary.

### 4.3 Workflow, retry and recovery
Each upload starts a workflow run; every agent's result and duration is stored. A document whose run failed, or
that has been stuck for more than 10 minutes, can be retried by its owner or an administrator: the same
document gets a new run, so no duplicate is created. At start-up, documents left unfinished by a stopped
server are processed again automatically.

### 4.4 Digital board and dashboards
- **Admin dashboard:** counts by status, approval queues by level, documents by department and type, agent
  activity, processing performance (average and slowest 5% per stage), chatbot usage.
- **Employee dashboard:** upload, own documents with stage-by-stage progress, recent activity; managers also
  see documents waiting for their approval.
- **Workflow board:** documents by stage, plus the reviewer's approval queue.
- **Visibility:** screens show live status refreshed by polling every few seconds (every 0.5 s while a
  document is being processed); there is no server push.
- **Document panel:** the uploaded PDF or image is shown inside the panel (Word files show their extracted
  text), with the decision, reasons, risk and confidence bars, and a timeline from upload to the final outcome.
- **Reports and export:** the documents a user may see, with the current filters, as CSV, Excel (.xlsx) or a
  printable PDF report, built without extra libraries.
- **Notifications:** in the app (bell and Notifications page) and, when an SMTP server is configured, by
  e-mail with a link to the document. A light and a dark theme are available.

### 4.5 Chatbot
The assistant retrieves only documents the user may see, then either a rule-based engine answers or an
optional language model words the answer. Every figure in a model's reply (amount, date, reference, count) is
checked against the retrieved documents; a reply with an unsupported figure is discarded and the rule-based
engine answers. The assistant is read-only: it never approves, rejects or submits anything. It handles
greetings, status questions, pending and awaiting-approval lists and counts, recent uploads, summaries,
questions about a period ("my last week documents", "how many invoices were rejected this month?", also in
Tamil and Tanglish), and follow-ups such as "why was this document escalated?" or simply "why?".

### 4.6 Learning from reviewers
A reviewer's type correction becomes a masked training example; a second administrator must accept it. A
retrain runs in a separate process; a gate compares the candidate with the live model on held-back and
hand-made documents, and only a candidate that passes can be activated. Rollback is one click.

### 4.7 Security
Argon2 password hashing; short-lived access tokens with a rotating httpOnly refresh cookie and server-side
sessions; role-based access checked on the server; account lockout; single-use reset tokens; rate limits on
sign-in; security headers; a complete audit trail including every policy and rule change (who, when, old and
new value).

### 4.8 Configuration
Administrators change thresholds, limits, automatic-decision switches, mandatory review, notification choices,
upload limits and the approval rules from the Settings screens; each change is validated, recorded and
applies to the next document. Policy defaults are listed in §3.3.

---

## 5. Results and Evaluation

All results use the default policy. Each data set is reported separately; they are not merged, and none of
them is a measure of accuracy on real documents.

### 5.1 Template-generated dataset (2,000 documents)

| Measure | Result |
|---|---|
| Classifier on the held-out split (400 documents): accuracy / macro F1 | 100% / 100% |
| Decision matches the expected label | 99.4% (1,987 / 2,000) |
| Risky documents wrongly approved | 0 of 925 |
| Valid documents wrongly rejected | 2 |
| PDF / DOCX decisions | 100% / 100% |
| Scanned images (OCR) | 98.0% (652 / 665) |

These documents come from templates, so the results are optimistic.

**Decisions and review load** (expected vs Lexora, 2,000 documents):

| Expected \ Lexora | APPROVE | REJECT | ESCALATE |
|---|---|---|---|
| APPROVE | 1,064 | 2 | 9 |
| REJECT | 0 | 204 | 2 |
| ESCALATE | 0 | 0 | 719 |

63.5% of documents were decided automatically and 36.5% went to a person, against 35.9% that the data set's
labels send to a person; the extra 0.6 points are mostly scans with an unread field. Every mistake except two
is in the safe direction (sent to a person instead of decided).

**Scan errors.** Of the 13 wrongly decided scans, 6 were leave forms whose balance table could not be read, 2 had an
unread supplier GSTIN, 2 an unread date, 1 an unread amount, and 2 were valid documents rejected because
OCR misread a number (an invoice total; a leave of "65 days"). Those two are the only automatic decisions that
went wrong in the run.

**Field reading** (true document type given; `python -m app.ml.evaluate_fields`):

| | PDF + DOCX (1,335) | Scans (665) |
|---|---|---|
| Fields the decision rules use | 100% | 97.9% |
| All fields | 100% | 94.1% |
| Values invented where the document has none | 0 | 0 |

### 5.2 Hand-made documents
Two sets of 40, written by the team to resemble real paperwork (other layouts and wording, typos, forwarded
e-mails, Tanglish, crooked scans, phone photos). The development set was used to find and fix weaknesses; the
held-out set was written before the fixes and evaluated once after them.

| Measure | Development (40) | Held-out (40) |
|---|---|---|
| Decision correct before the fixes | 75.0% | 57.5% |
| Decision correct after the fixes | 95.0% (38/40) | 92.5% (37/40) |
| Document type correct | 97.5% | 97.5% |
| Risky documents wrongly approved | 0 of 24 | 0 of 23 |
| Macro F1, document type | 0.978 | 0.975 |
| Macro F1, decision (approve / reject / escalate) | 0.941 | 0.941 |

Per-class precision, recall and F1 and the confusion matrices for each set: `python -m app.ml.evaluate_realworld`
(saved to `dataset/processed/realworld_metrics.json`). The F1 values were measured by the author after the
metrics were added; the accuracies match the earlier runs.

All remaining mistakes are safe ones: documents sent to a person instead of being decided automatically. The
held-out set is now part of the retraining gate, so a third set (`dataset/realworld/final/`) is reserved for an
unbiased check. *[Third set result: to be added]*

### 5.3 Model choice and thresholds

**Baselines** on the same TF-IDF features and training split (`python -m app.ml.paper_analysis`):

| Model | Template test (400): accuracy / macro F1 | Hand-made (80): accuracy / macro F1 |
|---|---|---|
| Logistic regression (used) | 100% / 1.000 | 97.5% / 0.976 |
| Multinomial Naive Bayes | 100% / 1.000 | 98.8% / 0.987 |
| Linear SVM | 100% / 1.000 | 98.8% / 0.988 |
| Keyword rules (no training) | 100% / 1.000 | 98.8% / 0.988 |

The models differ by one document out of 80, which is not a meaningful difference: document-type
classification is easy for these five types, even for keyword rules. Logistic regression was chosen because it
gives class probabilities that are usually reasonably calibrated, which the confidence bands depend on (a linear
SVM gives no probabilities, and Naive Bayes probabilities tend to be pushed towards 0 and 1), and because it retrains in under a second for the
learning loop. The difficult part of the task is reading the fields and applying the policy, not the type.

**Threshold sweep** of the "rules may decide" bar on the 80 hand-made documents:

| Bar | Decision accuracy | Sent to a person | Clean documents decided automatically | Risky wrongly approved |
|---|---|---|---|---|
| 0.60 | 96.2% | 47.5% | 93.9% | 0 |
| 0.70 | 95.0% | 48.8% | 90.9% | 0 |
| **0.75 (default)** | 93.8% | 50.0% | 87.9% | 0 |
| 0.85 | 90.0% | 53.8% | 78.8% | 0 |
| 0.95 | 63.7% | 80.0% | 33.3% | 0 |

No risky document was approved at any bar, because risky documents are stopped by the business rules and the
risk score, not by confidence. A higher bar only sends more clean documents to people. On these 80 documents a
lower bar (0.60) would have been slightly more accurate; 0.75 was kept as a safety margin because 80 documents
are too few to tune on, and the held-out set must not be used for tuning. On the template documents the bar has
no effect (only 1 of 2,000 had confidence below 0.95). The lower bar (0.45) never changes a decision; it only
decides whether the reviewer is asked to classify or to confirm the type.

### 5.4 Real documents
*[To be added: 10–20 anonymised real documents, labelled before evaluation and run with
`python -m app.ml.evaluate_realworld --source real`. Report the result even if it is lower.]*

### 5.5 Processing time
- The earlier version paused 0.35 s after each of the six stages for animation, i.e. 2.1 s per document; this
  is now off by default. (2.1 s = 6 × 0.35 s, a calculation, not a timing.)
- Scans, measured by the author in a Linux environment on 60 scans: the second OCR reading was skipped for 77%
  of them, and the average OCR time fell from 1.89 s to 0.97 s per scan. Decision accuracy on the 665 scans was
  96.7% (643 / 665) with this rule, against 96.5% (642 / 665) when every scan was read twice. The leave-balance
  fix (the last change before the code freeze) then brought it to 98.0% (652 / 665); all results in §5.1 come from
  that final run, with the rule in place.
- *[On the team's laptop: average and slowest-5% times from the admin dashboard's Processing performance panel.]*

### 5.6 Testing
208 automated backend tests (`python -m pytest`, all passing) cover validation, extraction, decisions, roles and approval
levels, rules, retry and restart recovery, the chatbot's permissions and grounding, the learning loop, security
and data integrity. They include the model-failure cases
(missing, corrupted and incompatible model files) and the evaluation metrics and exports. *[Confirm the count
on the team's laptop before submission.]*

### 5.7 Problem statement → evidence

| Problem point | What Lexora does | Evidence |
|---|---|---|
| 1. Manual processing causes delays and errors | Six agents process every upload automatically | Decision fields read correctly: 100% (digital), 97.9% (scans), no invented values; 99.4% decisions on 2,000 documents |
| 2. Classification and approval are inefficient | ML classification with confidence bands; policy rules decide routine cases | 100% on the 400-document split; 95.0% / 92.5% decisions on hand-made sets |
| 3. Routing and escalation depend on humans | Only uncertain or risky documents go to people, routed by authority level and approval rules | 0 risky documents approved on any set; level enforcement covered by tests |
| 4. No real-time visibility | Dashboards, workflow board, per-stage progress, notifications, audit trail | Live status refreshed every few seconds (0.5 s while processing) |
| 5. No unified platform | One application: agents, chatbot, dashboards, administration, model management | Single FastAPI + React deployment |

---

## 6. Limitations
1. **No real-document evaluation yet.** All results come from template-generated or team-written documents.
2. **Model availability.** If the trained model cannot be loaded, documents are typed by keywords and all are
   sent to a person (confidence capped below the decision bar), so the system is safe but no longer automatic.
3. **Classical classifier.** TF-IDF does not use layout; unusual layouts rely on the extraction rules.
4. **OCR quality** limits scans: supplier GSTIN 88.0% and leave balance 91.0% on scans; fields only shown to people are
   lower (all fields 94.1%) because the second OCR reading runs only when a decision field is missing.
5. **Chatbot grounding is per figure, not per claim.** A correct number attached to the wrong item is not
   caught, and numbers written in words are not checked. The chatbot is read-only by design.
6. **Polling, not push.** Status refreshes every few seconds rather than instantly.
7. **Single-server design.** SQLite with one server process, an in-memory rate limiter, background tasks in
   the web process, and restart recovery that assumes one process. Scaling needs PostgreSQL, Redis and a
   task queue.
8. **Speed figures** other than those measured on the team's laptop were measured by the author in a
   different environment.

---

## 7. Conclusion and Future Work
Lexora shows that document workflows can be automated safely when machine learning is combined with explicit
policy rules and authority levels: routine documents are decided in seconds, risky ones always reach a person
with the right authority, and every step is recorded. On the documents available, no risky document was
approved automatically.

Future work: evaluation on real documents; layout-aware extraction; per-claim checking of chatbot answers;
server push for status updates; PostgreSQL, Redis and a job queue for several servers; approval delegation,
overdue (SLA) alerts and document version history.

---

## References
1. M. Wooldridge, *An Introduction to MultiAgent Systems*, 2nd ed. Wiley, 2009.
2. F. Sebastiani, "Machine learning in automated text categorization," *ACM Computing Surveys*, vol. 34, no. 1, pp. 1–47, 2002.
3. G. Salton and C. Buckley, "Term-weighting approaches in automatic text retrieval," *Information Processing & Management*, vol. 24, no. 5, pp. 513–523, 1988.
4. F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *Journal of Machine Learning Research*, vol. 12, pp. 2825–2830, 2011.
5. R. Smith, "An overview of the Tesseract OCR engine," in *Proc. ICDAR*, 2007.
6. Y. Xu et al., "LayoutLM: Pre-training of text and layout for document image understanding," in *Proc. KDD*, 2020.
7. W. M. P. van der Aalst, *Process Mining: Data Science in Action*, 2nd ed. Springer, 2016.
8. P. Lewis et al., "Retrieval-augmented generation for knowledge-intensive NLP tasks," in *Proc. NeurIPS*, 2020.
9. Z. Ji et al., "Survey of hallucination in natural language generation," *ACM Computing Surveys*, vol. 55, no. 12, 2023.
10. A. Biryukov, D. Dinu and D. Khovratovich, "Argon2: New generation of memory-hard functions for password hashing and other applications," in *Proc. IEEE EuroS&P*, 2016.
11. M. Jones, J. Bradley and N. Sakimura, "JSON Web Token (JWT)," RFC 7519, IETF, 2015.
