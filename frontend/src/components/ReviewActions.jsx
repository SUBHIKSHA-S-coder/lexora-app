import { useState } from "react";
import { useUI } from "../context/UIContext";
import { errorMessage } from "../services/api";
import { approveDocument, rejectDocument } from "../services/documentService";
import { ConfirmDialog } from "./Dialog";
import { docLabel, typeLabel } from "../utils/format";

const TYPES = ["invoice", "contract", "email", "leave", "report"];

/** Comment box + document type + Approve / Reject for an escalated document (authorised reviewers only; the API
 *  checks the approval level too). Each decision is confirmed first, because it is final and recorded with the name.
 *  Changing the type corrects the document and queues a training example for another admin to accept. */
export default function ReviewActions({ doc, onDecided, compact = false }) {
  const { toast } = useUI();
  const [comments, setComments] = useState("");
  const [type, setType] = useState(TYPES.includes(doc.document_type) ? doc.document_type : "");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);      // "approve" | "reject" while the confirmation is open
  const changed = type && type !== doc.document_type;

  async function act(approve) {
    setBusy(true);
    try {
      const d = await (approve ? approveDocument : rejectDocument)(doc.id, comments.trim() || null, doc.version_id,
        changed ? type : null);
      onDecided?.(d);
    } catch (e) {
      toast(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-2.5">
      <label className="grid gap-1 text-sm">
        <span className="text-muted">Document type</span>
        <select className="field text-sm" value={type} onChange={(e) => setType(e.target.value)} aria-label="Document type">
          {!type && <option value="">Choose the correct type</option>}
          {TYPES.map((t) => (
            <option key={t} value={t}>{typeLabel(t)}{t === doc.document_type ? " (as classified)" : ""}</option>
          ))}
        </select>
        {changed && (
          <span className="text-xs text-muted">
            The type will be corrected to {typeLabel(type)} and sent to the training queue for another administrator to check.
          </span>
        )}
      </label>
      <textarea value={comments} onChange={(e) => setComments(e.target.value)} rows={compact ? 2 : 3}
        className="field resize-y text-sm" placeholder="Note for the record (optional)" aria-label="Reviewer note" />
      <div className="grid grid-cols-2 gap-2">
        <button className="btn-approve" disabled={busy} onClick={() => setConfirm("approve")}>Approve</button>
        <button className="btn-reject" disabled={busy} onClick={() => setConfirm("reject")}>Reject</button>
      </div>
      <ConfirmDialog open={!!confirm} danger={confirm === "reject"}
        title={`${confirm === "approve" ? "Approve" : "Reject"} ${docLabel(doc)}?`}
        confirmText={confirm === "approve" ? "Approve" : "Reject"}
        message={<p>This decision is final and is recorded with your name{comments.trim() ? " and your note" : ""}.
          {changed ? ` The type will also be corrected to ${typeLabel(type)}.` : ""}</p>}
        onClose={() => setConfirm(null)}
        onConfirm={() => act(confirm === "approve")} />
    </div>
  );
}
