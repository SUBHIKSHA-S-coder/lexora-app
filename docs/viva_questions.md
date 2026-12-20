# Viva preparation: likely questions and answers

Answers describe what the code does. Numbers are from the repository's result files; say which data set a
number comes from, and never present the template-generated results as real-world accuracy.

## The problem and the idea

**1. What problem does Lexora solve?**
Organisations route invoices, contracts, e-mails, leave applications and reports through people who read,
classify and approve each one by hand: slow, inconsistent, and hard to track. Lexora reads, classifies and
checks every document against the organisation's policy; routine low-risk documents are decided automatically,
uncertain or risky ones go to a person with the authority to decide them, and every step is visible and logged.

**2. How is it different from a document management system?**
A document management system stores and finds files. Lexora also *decides*: it extracts the fields that matter
(GSTIN, PO number, totals, leave balance, contract value, sign-offs), applies the policy, scores the risk, and
routes the document to the right reviewer, with the reasons shown for every decision.

**3. What is the actual innovation?**
Not a new algorithm. The contribution is combining classical ML, OCR and explicit policy rules so that automation
is used only where it is safe: confidence bands, a risk score, configurable approval rules that can only escalate,
authority levels enforced on the server, and a fail-safe when the model is unavailable. On every data set
evaluated, no risky document was approved automatically.

## Architecture

**4. Why a multi-agent architecture?**
Each stage has one responsibility, its own input and output, and its own log entry with duration and errors:
ingestion, extraction, classification, decision, escalation, notification. The orchestrator runs them in order
and passes a shared context. This makes each step testable and explainable, and an agent failure escalates the
document instead of leaving it stuck. They are cooperating software agents running rules and a classical ML
model, not autonomous language-model agents.

**5. What does each agent do?**
- *Ingestion*: allowed format, real file type (a renamed file is refused), size, SHA-256 duplicate check.
- *Extraction*: reads text (PyMuPDF, python-docx, Tesseract for scans) and extracts fields with pattern rules.
- *Classification*: TF-IDF + logistic regression predicts the type with a confidence.
- *Decision*: business rules, risk score, then the approval rules; APPROVE, REJECT or ESCALATE with reasons.
- *Escalation*: assigns the least-busy reviewer at the required level, with a review deadline.
- *Notification*: tells the uploader the outcome and the reviewer about an assignment.

**6. What happens if the server stops in the middle of processing?**
At start-up, documents left pending or processing are processed again; the same document gets a new run, so no
copy is made. A stuck or failed document can also be retried by its owner or an administrator. Neither applies
to a document a person has already decided.

## Document processing and ML

**7. How does OCR work, and what if it fails?**
Tesseract reads each scanned page. If the first reading is missing a field the decision needs, the page is read
again after deskewing, upscaling and removing table lines, and the better reading is kept. A value that cannot be
read is left empty, never guessed, so the document goes to a person. An unreadable file is escalated, never
approved.

**8. How is the document type classified?**
Text is cleaned and turned into TF-IDF features (word unigrams and bigrams); a logistic regression with balanced
class weights gives a probability per type. The model was trained on 2,000 template-generated documents (400 per
type) with two noisy augmented copies per training document. If under 40% of a document's words are known to the
model, its confidence is not trusted (out-of-scope check).

**9. Why TF-IDF and logistic regression, not a deep model?**
Five types with distinctive vocabulary; the model is fast, explainable (the words behind a decision can be
inspected), needs no GPU, and retrains in seconds, which the learning loop needs. Layout-aware models such as
LayoutLM would read forms better but need labelled data and much more compute; that is future work.

**9a. Keyword rules scored 98.8% on the hand-made documents and your model 97.5%. Why use ML at all?**
Because identifying the type is the easy part for these five document types; the difference is one document
out of 80 and not meaningful, and real documents may differ (not yet measured). The model is used for what
keywords cannot give: (1) a probability for each type, which the confidence bands need, so an unsure
document goes to a person instead of being decided; keyword counts have no meaningful probability, which is
why the system escalates everything when it has only keywords; (2) learning from reviewers: corrections become
training examples and a retrained version must pass the gate before it is used. The hard part of the task is
reading the fields and applying the policy, and the report says so.

**10. What if the trained model is missing or broken?**
The classifier is marked unavailable and documents are typed by keywords only as a suggestion. That suggestion's
confidence is capped below the decision bar, and the Decision Agent escalates every such document as its last
step, whatever the rules said. Administrators see a warning; employees see only that a person will check the
document. Tests cover missing, corrupted and incompatible model files.

## Decisions and approvals

**11. How does the decision engine work?**
1. Confidence: at or above 0.75 the rules may decide; 0.45–0.75 a person confirms; below 0.45 a person classifies.
2. Business rules per type (for example invoice totals must add up and need a GSTIN and PO number; automatic
   approval up to Rs 5,00,000).
3. Risk score 0–100; at 60 or above the document is always escalated.
4. Approval rules (amount tiers, vendor, department, document type) can only escalate or raise the level.

**12. How are risks identified?**
Missing or inconsistent fields, values above policy limits, unreadable values, duplicates, low confidence, and
type-specific flags (unlimited liability, high-severity incidents, back-dated leave). They add up to the risk
score and appear as reasons on the document.

**13. How does the approval hierarchy work?**
Employee, manager, administrator, senior administrator. Each escalated document records the level it needs.
The server refuses a decision from anyone below that level (HTTP 403) and hides the document from their queue.
Managers decide only their department's documents and never their own. Only a senior administrator can grant
or manage the senior administrator role.

**14. Can a high confidence score override a rule that needs a person?**
No. Rules that send a document to a person always win; the approval rules can only escalate; mandatory review and
"automatic approval off" switches escalate everything; and when the model is unavailable, every document is
escalated.

## Chatbot and security

**15. How does the chatbot get its information?**
It retrieves only documents the user may see (permission filter first, then search), and answers either with its
rule-based engine or, if a local language model is configured, with the model. Every figure in a model's answer
is checked against the retrieved documents; an answer with an unsupported figure is discarded and the rule-based
engine answers instead. The chatbot is read-only: it never approves, rejects or submits anything.

**16. Could the chatbot reveal another employee's document?**
No: retrieval is filtered by the same permission rules as the rest of the application before any search, and a
test checks that another user's reference returns "can't find".

**17. How is unauthorised access prevented?**
Passwords hashed with Argon2; short-lived access tokens with a rotating httpOnly refresh cookie and server-side
sessions; every endpoint checks the role and document ownership on the server; account lockout and rate limits on
sign-in; uploads stored under random names (no path traversal); every policy and rule change is audited.

## Evaluation and limitations

**18. How is performance evaluated?**
Separately per data set, never merged:
- 2,000 template-generated documents: classifier 100% on the 400-document held-out split; decisions 99.4%;
  0 of 925 risky documents approved. Optimistic, because the documents come from templates.
- Two sets of 40 team-written documents resembling real paperwork: decisions 95.0% (development) and 92.5%
  (held-out), 0 risky documents approved in each; per-class precision, recall, F1 and confusion matrices from
  `python -m app.ml.evaluate_realworld`.
- Real documents: *[result to be added]*.

**19. Is "real-time" really real-time?**
Near real-time: the screens poll the server every few seconds, every 0.5 s while a document is being processed.
There is no server push; WebSockets or server-sent events would be the next step for many users.

**20. What are the limitations?**
No real-document evaluation yet; classical classifier without layout; OCR limits on scans (supplier GSTIN 88.0%,
leave balance 91.0%); chatbot grounding is per figure, not per claim; polling rather than push; a single-server
design (SQLite, in-memory rate limits, restart recovery assuming one process).
