# Your real documents

Put real invoices, bills, contracts, leave letters, e-mails or reports here (PDF, DOCX, PNG, JPG),
then add one row per file to `../labels.csv` with `source` set to `real`, for example:

    real/electricity_bill.jpg,invoice,ESCALATE,real,jpg,no PO number on a utility bill
    real/leave_letter_kavya.docx,leave,APPROVE,real,docx,2 days casual within balance

Columns: file, doc_type (invoice | contract | email | leave | report), expected_decision
(APPROVE | REJECT | ESCALATE, or ROUTE | ARCHIVE for e-mails), source, format, why.

Then from `backend/`:

    python -m app.ml.evaluate_realworld --source real

Hide names, phone numbers and account numbers before adding a document if it will be shared.
