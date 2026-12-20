# Third hand-made set (`source=final`)

The number to quote for "unseen hand-made documents" once Lexora starts learning from reviewers.

Why a third set: the development set (`make_handmade.py`) was used to fix the extractors, and the held-out set
(`make_holdout.py`) is now used by the retraining gate as a "must not get worse" barrier. An admin who keeps
retraining until the gate passes is selecting on those two sets, so they slowly stop being unseen. This set is
never read by the gate, by retraining or while changing code.

**Who writes it:** someone who did not write the extractors or the other two sets (e.g. Jaya or Subhiksha), so it
does not share the same wording habits. Ideally it is written from real paperwork they have seen (old bills,
leave letters, college circulars), with personal details changed.

**How:**
1. About 40 documents, 8 per type (invoice, contract, email, leave, report): PDF, DOCX, phone photos and scans.
   Mix clean ones and ones each rule should stop (see README "How a document flows").
2. Save them here (`dataset/realworld/final/`).
3. Add a row per file to `dataset/realworld/labels.csv` with `source` = `final`:
   `final/shop_bill.jpg,invoice,ESCALATE,final,jpg,no GSTIN on a shop bill`
4. Write the expected decision *before* running Lexora on the files.
5. Run once: `python -m app.ml.evaluate_realworld --source final`. Do not change code or retrain because of what
   it shows; if you do, the set is used and a new one is needed.
