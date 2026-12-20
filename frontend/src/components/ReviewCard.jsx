import { motion } from "framer-motion";
import { forwardRef, useEffect, useRef, useState } from "react";
import { useUI } from "../context/UIContext";
import { getDocument } from "../services/documentService";
import { fieldLabel, fieldValue, pct, requiredLevel, riskColor, roleLabel, timeAgo, typeLabel } from "../utils/format";
import ReviewActions from "./ReviewActions";
import Stamp from "./Stamp";

const FACTS = ["vendor", "grand_total", "po_number", "party_b", "term_months", "annualised_value", "liability",
  "employee_name", "leave_type", "num_days", "leave_balance", "medical_certificate", "report_type", "severity",
  "variance_pct", "from", "subject", "email_category"];

/** One escalated document in the approval queue. After a decision it shows the outcome, then leaves the list. */
const ReviewCard = forwardRef(function ReviewCard({ doc, onDone }, ref) {
  const { openDocument } = useUI();
  const [fields, setFields] = useState(null);
  const [decided, setDecided] = useState(null);

  const doneRef = useRef(onDone);
  doneRef.current = onDone;
  useEffect(() => {
    if (!decided) return;
    const t = setTimeout(() => doneRef.current?.(decided), 1100);   // show the outcome, then leave
    return () => clearTimeout(t);
  }, [decided]);
  useEffect(() => { getDocument(doc.id).then((d) => setFields(d.fields || {})).catch(() => setFields({})); }, [doc.id]);

  const facts = FACTS.filter((k) => fields?.[k] !== undefined && fields[k] !== null && fields[k] !== "").slice(0, 6);

  return (
    <motion.article ref={ref} layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 40, transition: { duration: 0.35 } }} transition={{ type: "spring", stiffness: 300, damping: 32 }}
      className="sheet relative grid gap-5 overflow-hidden p-5 md:grid-cols-[1fr_270px]">
      <span className="absolute inset-y-0 left-0 w-1 bg-escalate" />
      <div className="min-w-0">
        <h3 className="text-[17px] font-semibold leading-tight">{doc.reference || doc.filename}</h3>
        <p className="text-[13.5px] text-muted">{typeLabel(doc.document_type)}{doc.sub_type ? ` / ${doc.sub_type}` : ""}, from {doc.owner_name}, {timeAgo(doc.created_at)}</p>
        <ul className="mt-3 list-disc pl-5">
          {(doc.decision_reasons || []).map((r) => <li key={r} className="my-0.5">{r}</li>)}
        </ul>
        {facts.length > 0 && (
          <dl className="mt-3.5 grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-4 gap-y-2 text-[13px]">
            {facts.map((k) => <div key={k}><dt className="text-muted">{fieldLabel(k)}</dt><dd className="m-0 break-words font-medium">{fieldValue(k, fields[k])}</dd></div>)}
          </dl>
        )}
      </div>
      <div className="grid content-start gap-3">
        <div className="flex items-center gap-3">
          <span className="text-[30px] font-bold leading-none tabular-nums" style={{ color: riskColor(doc.risk_score) }}>{doc.risk_score}</span>
          <span className="text-[12.5px] leading-tight text-muted">Risk score / 100<br />Confidence {pct(doc.confidence)}</span>
        </div>
        <p className="text-[12.5px] text-muted">Approval level: <b className="font-semibold text-fg">{roleLabel(requiredLevel(doc))}</b> or above</p>
        {decided ? (
          <motion.div initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} className="grid place-items-center gap-2 rounded-lg bg-subtle py-6">
            <Stamp status={decided.status} size="lg" slam />
            <span className="text-[13px] text-muted">Decision recorded</span>
          </motion.div>
        ) : <ReviewActions doc={doc} compact onDecided={setDecided} />}
        <button className="link text-left text-sm" onClick={() => openDocument(doc.id)}>Open full details</button>
      </div>
    </motion.article>
  );
});

export default ReviewCard;
