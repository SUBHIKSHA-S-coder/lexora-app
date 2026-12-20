import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown, ExternalLink, RotateCcw, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext";
import api, { downloadFile, errorMessage } from "../services/api";
import { deleteDocument, getDocument, getWorkflow, restoreDocument, retryDocument } from "../services/documentService";
import { ConfirmDialog } from "./Dialog";
import { canReview, fieldLabel, fieldValue, fmtDateTime, isWorking, pct, requiredLevel, riskColor, roleLabel, STATUS, typeLabel } from "../utils/format";
import ReviewActions from "./ReviewActions";
import StatusBadge from "./StatusBadge";

function Section({ title, children }) {
  return (
    <section className="sheet mx-5 mt-4 px-5 py-4">
      <h3 className="mb-3 text-base font-semibold">{title}</h3>
      {children}
    </section>
  );
}

/** A thin bar for a 0-100 value, filled once when it appears. */
function Meter({ value, color, label }) {
  return (
    <span className="flex items-center gap-2.5" aria-label={label}>
      <span className="h-1.5 w-28 overflow-hidden rounded-full bg-[#EEF1F6]">
        <motion.span className="block h-full rounded-full" style={{ background: color }} initial={{ width: 0 }}
          animate={{ width: `${Math.max(0, Math.min(100, value))}%` }} transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }} />
      </span>
    </span>
  );
}

/** A section that opens and closes (for long content such as the extracted text). */
function Fold({ title, children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="sheet mx-5 mt-4">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="flex w-full items-center justify-between rounded-xl px-5 py-4 text-left text-base font-semibold hover:bg-subtle">
        {title}
        <motion.span animate={{ rotate: open ? 180 : 0 }} transition={{ duration: 0.2 }}><ChevronDown size={18} className="text-muted" /></motion.span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div key="body" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }} className="overflow-hidden">
            <div className="px-5 pb-4">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}

/** The uploaded file itself, shown in the panel: PDFs in the browser's viewer, PNG/JPG as an image.
 *  Fetched with the user's token (the same permission check as "Open the original file"). */
function Preview({ doc }) {
  const ext = (doc.filename.split(".").pop() || "").toLowerCase();
  const kind = ext === "pdf" ? "pdf" : ["png", "jpg", "jpeg"].includes(ext) ? "image" : null;
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!kind || doc.deleted_at) return;
    let href, stop = false;
    api.get(`/api/documents/${doc.id}/file`, { responseType: "blob" })
      .then((r) => {
        if (stop) return;
        const blob = kind === "pdf" ? new Blob([r.data], { type: "application/pdf" }) : r.data;
        href = URL.createObjectURL(blob);
        setUrl(href);
      })
      .catch(() => !stop && setFailed(true));
    return () => { stop = true; if (href) URL.revokeObjectURL(href); };
  }, [doc.id, kind, doc.deleted_at]);
  if (doc.deleted_at) return null;
  if (!kind) {
    return <p className="text-sm text-muted">{ext === "docx" ? "Word files cannot be shown in the browser; the extracted text is below." : "This file type cannot be shown in the browser; open the original file instead."}</p>;
  }
  if (failed) return <p className="text-sm text-reject">The file could not be loaded.</p>;
  if (!url) return <span className="skeleton block h-[420px] w-full" />;
  return kind === "pdf"
    ? <iframe src={url} title={`Preview of ${doc.filename}`} className="h-[520px] w-full rounded-lg border border-rule bg-white" />
    : <motion.img src={url} alt={`Scan of ${doc.filename}`} initial={{ opacity: 0 }} animate={{ opacity: 1 }}
        className="max-h-[620px] w-full rounded-lg border border-rule bg-white object-contain" />;
}

function KV({ rows }) {
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-0.5 text-sm sm:grid-cols-[150px_1fr] sm:gap-y-1.5">
      {rows.map(([k, v]) => [<dt key={k + "k"} className="mt-1.5 text-muted sm:mt-0">{k}</dt>, <dd key={k + "v"} className="m-0 break-words">{v}</dd>])}
    </dl>
  );
}

/** Slide-over with everything about one document: decision, agent trail, fields, text. */
export default function DocumentDrawer({ id, onClose, toast }) {
  const { user, isAdmin } = useAuth();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [doc, setDoc] = useState(null);
  const [wf, setWf] = useState(null);
  const [error, setError] = useState(null);
  const panel = useRef(null);

  useEffect(() => {
    if (!id) return;
    let stop = false, t;
    setError(null);
    const load = async () => {
      try {
        const [d, w] = await Promise.all([getDocument(id), getWorkflow(id)]);
        if (stop) return;
        setDoc(d); setWf(w);
        if (isWorking(d.status)) t = setTimeout(load, 500);
      } catch (e) { if (!stop) setError(errorMessage(e)); }
    };
    setDoc(null); setWf(null);
    load();
    panel.current?.focus();
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => { stop = true; clearTimeout(t); window.removeEventListener("keydown", esc); };
  }, [id, onClose]);

  const open = !!id;
  const fields = Object.entries(doc?.fields || {}).filter(([, v]) => v !== null && v !== "");
  const scores = Object.entries(doc?.scores || {}).sort((a, b) => b[1] - a[1]);
  const flags = doc?.risk_flags || [];
  const canRetry = doc?.can_retry && (isAdmin || doc.user_id === user?.id);
  async function retry() {
    setRetrying(true);
    try {
      setDoc({ ...doc, ...(await retryDocument(doc.id)) });
      toast?.("Sent through the agents again");
      setTimeout(async () => { try { setDoc(await getDocument(doc.id)); setWf(await getWorkflow(doc.id)); } catch { /* the next open refreshes */ } }, 1200);
    } catch (e) { toast?.(errorMessage(e)); } finally { setRetrying(false); }
  }
  const canDelete = doc && !doc.deleted_at && doc.status !== "UNDER_REVIEW" && (isAdmin || doc.user_id === user?.id);
  const run = wf?.runs?.[wf.runs.length - 1];
  const approval = wf?.approvals?.[wf.approvals.length - 1];

  return (
    <>
      <div onClick={onClose} className={`fixed inset-0 z-40 bg-ink/30 backdrop-blur-[2px] transition-opacity duration-300 ${open ? "opacity-100" : "pointer-events-none opacity-0"}`} />
      <aside ref={panel} tabIndex={-1} aria-label="Document details"
        className={`fixed inset-y-0 right-0 z-50 w-[min(640px,100vw)] overflow-y-auto bg-paper pb-10 shadow-float outline-none transition-transform duration-[420ms] ease-[var(--ease-snap)] ${open ? "translate-x-0" : "translate-x-[105%]"}`}>
        <div className="sticky top-0 z-10 border-b border-rule bg-sheet/95 px-6 pb-5 pt-6 backdrop-blur">
          <div className="flex items-center gap-2.5 pr-12">
            <h2 className="truncate text-[22px] font-bold leading-tight tracking-[-0.02em]">{doc ? doc.reference || doc.filename : <span className="skeleton inline-block h-6 w-48 align-middle" />}</h2>
            {doc?.status && <StatusBadge status={doc.status} />}
          </div>
          <p className="mt-1 text-[14px] text-muted">{doc && `${typeLabel(doc.document_type)}${doc.sub_type ? `, ${doc.sub_type}` : ""}. Submitted by ${doc.owner_name}, ${fmtDateTime(doc.created_at)}`}</p>
          <button onClick={onClose} aria-label="Close details" className="absolute right-4 top-4 grid h-9 w-9 place-items-center rounded-lg text-muted transition-colors hover:bg-paper hover:text-ink"><X size={20} /></button>
        </div>
        {error && <p className="m-5 rounded-lg bg-[#FBE5E9] p-4 text-reject">{error}</p>}
        {doc?.deleted_at && (
          <div className="mx-5 mt-4 flex items-center justify-between rounded-lg border border-dashed border-reject bg-[#FDF2F4] px-4 py-3 text-sm">
            <span>In the trash since {fmtDateTime(doc.deleted_at)}.</span>
            {isAdmin && <button className="link inline-flex items-center gap-1" onClick={async () => { try { setDoc({ ...doc, ...(await restoreDocument(doc.id)) }); toast?.("Restored"); } catch (e) { toast?.(errorMessage(e)); } }}><RotateCcw size={14} />Restore</button>}
          </div>
        )}
        {doc && (
          <>
            <Section title="AI recommendation and decision">
              <KV rows={[
                ["Status", <StatusBadge key="s" status={doc.status} />],
                ["Decided by", approval ? `${approval.reviewer_name}, ${fmtDateTime(approval.created_at)}` : doc.status === "ESCALATED" ? "Awaiting approval by an authorised reviewer" : isWorking(doc.status) ? "Processing" : "Automated policy decision"],
                ...(doc.status === "ESCALATED" && !approval ? [["Approval level", `${roleLabel(requiredLevel(doc))} or above`]] : []),
                ...(doc.attempts > 1 ? [["Attempts", String(doc.attempts)]] : []),
                ...(approval?.comments ? [["Reviewer note", approval.comments]] : []),
                ["Reasons", (doc.decision_reasons || []).join("\n") || "-"],
                ["Risk score", <span key="r" className="flex flex-wrap items-center gap-3"><span><b style={{ color: riskColor(doc.risk_score) }}>{doc.risk_score}</b> / 100</span>
                  <Meter value={doc.risk_score} color={riskColor(doc.risk_score)} label={`Risk ${doc.risk_score} of 100`} /></span>],
                ...(doc.confidence != null ? [["Type confidence", <span key="c" className="flex flex-wrap items-center gap-3"><span className="tabular-nums">{pct(doc.confidence)}</span>
                  <Meter value={doc.confidence * 100} color="var(--color-accent)" label={`Confidence ${pct(doc.confidence)}`} /></span>]] : []),
                ...(doc.routed_to ? [["Routed to", doc.routed_to]] : []),
              ].map(([k, v]) => [k, typeof v === "string" ? <span className="whitespace-pre-line">{v}</span> : v])} />
              {flags.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {flags.map((f) => <span key={f.flag} className="rounded-full bg-[#FFF3DC] px-2.5 py-0.5 text-[12.5px] text-[#7A4E00]">{f.flag} +{f.points}</span>)}
                </div>
              )}
              {canReview(user, doc) && (
                <div className="mt-4"><ReviewActions doc={doc} onDecided={(d) => setDoc((x) => ({ ...x, ...d }))} /></div>
              )}
              {canRetry && (
                <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-rule bg-subtle px-4 py-3 text-sm">
                  <span className="flex-1">{isWorking(doc.status) ? "Processing has not finished for a long time." : "The agents could not finish this document."} It can be sent through again; no copy is created.</span>
                  <button className="btn btn-ghost inline-flex items-center gap-1.5" onClick={retry} disabled={retrying}><RotateCcw size={14} />{retrying ? "Sending" : "Try again"}</button>
                </div>
              )}
            </Section>

            <Section title="Processing history">
              <ol className="ml-2 border-l-2 border-rule pl-5">
                <li className="relative pb-3.5 text-sm">
                  <span className="absolute -left-[31px] top-0.5 grid h-[18px] w-[18px] place-items-center rounded-full bg-ink text-white"><Upload size={10} strokeWidth={3} /></span>
                  <b className="font-semibold">Uploaded</b> by {doc.owner_name}
                  <span className="block text-xs text-muted">{fmtDateTime(doc.created_at)}</span>
                </li>
                {(run?.logs || []).map((l, i) => (
                  <motion.li key={l.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.05 }} className="relative pb-3.5 text-sm">
                    <span className={`absolute -left-[31px] top-0.5 grid h-[18px] w-[18px] place-items-center rounded-full text-white ${l.success ? "bg-accent" : "bg-reject"}`}>
                      {l.success ? <Check size={11} strokeWidth={3} /> : <X size={11} strokeWidth={3} />}
                    </span>
                    <b className="font-semibold">{l.agent_name}</b> {l.action}
                    <span className="block text-xs text-muted">{fmtDateTime(l.timestamp)}, {l.duration_ms} ms</span>
                  </motion.li>
                ))}
                {isWorking(doc.status) && <li className="flex items-center gap-2 text-sm text-accent"><span className="pulse-dot h-2 w-2 rounded-full bg-accent" />Processing</li>}
                {(wf?.approvals || []).map((a) => (
                  <li key={`a${a.id}`} className="relative pb-3 text-sm">
                    <span className={`absolute -left-[31px] top-0.5 grid h-[18px] w-[18px] place-items-center rounded-full text-white ${a.decision === "APPROVED" ? "bg-approve" : "bg-reject"}`}><Check size={11} strokeWidth={3} /></span>
                    <b>{a.reviewer_name}</b> {a.decision.toLowerCase()} the document{a.comments ? `: "${a.comments}"` : ""}
                    <span className="block text-xs text-muted">{fmtDateTime(a.created_at)}</span>
                  </li>
                ))}
                {STATUS[doc.status]?.stamp && (
                  <motion.li initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="relative text-sm">
                    <span className="absolute -left-[31px] top-0.5 h-[18px] w-[18px] rounded-full ring-4 ring-sheet" style={{ background: STATUS[doc.status].color }} />
                    <b className="font-semibold" style={{ color: STATUS[doc.status].color }}>{STATUS[doc.status].label}</b>
                    <span className="text-muted">{doc.status === "ESCALATED" ? ": waiting for a person to decide" : approval ? ` by ${approval.reviewer_name}` : " by the policy rules"}</span>
                  </motion.li>
                )}
              </ol>
            </Section>

            {scores.length > 0 && (
              <Section title="Classification scores">
                <div className="grid gap-2">
                  {scores.map(([k, v], i) => (
                    <div key={k} className="grid grid-cols-[80px_1fr_44px] items-center gap-3 text-sm">
                      <span>{typeLabel(k)}</span>
                      <span className="h-2 overflow-hidden rounded bg-[#EEF1F6]"><motion.span className={`block h-full rounded ${i ? "bg-carbon" : "bg-accent"}`} initial={{ width: 0 }} animate={{ width: `${v * 100}%` }} transition={{ duration: 0.7, delay: i * 0.05 }} /></span>
                      <span className="text-right tabular-nums">{pct(v)}</span>
                    </div>
                  ))}
                </div>
              </Section>
            )}

            <Section title="Extracted fields">
              {fields.length ? <KV rows={fields.map(([k, v]) => [fieldLabel(k), fieldValue(k, v)])} /> : <p className="text-sm text-muted">No fields were extracted.</p>}
              {doc.entities && Object.keys(doc.entities).length > 0 && (
                <>
                  <h4 className="mb-2 mt-4 text-sm font-semibold">Named entities</h4>
                  <KV rows={Object.entries(doc.entities).map(([k, v]) => [k, v.join(", ")])} />
                </>
              )}
            </Section>

            {/* the original file stays one click away; the long text below is folded */}
            <div className="mx-5 mt-3">
              {!doc.deleted_at && (
                <button className="link inline-flex items-center gap-1.5 text-sm" onClick={() => downloadFile(`/api/documents/${doc.id}/file`, doc.filename, { open: true }).catch((e) => toast?.(errorMessage(e)))}>
                  Open the original file <ExternalLink size={14} />
                </button>
              )}
            </div>
            <Fold title="Document preview" defaultOpen>
              <Preview doc={doc} />
            </Fold>
            <Fold title="Extracted text">
              <p className="mb-2 text-sm text-muted">Source: {doc.extraction_method || "-"}</p>
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-subtle p-3 text-[12.5px] leading-relaxed">{doc.text_preview || "No text yet."}</pre>
              <p className="mt-3 break-all font-mono text-[11.5px] text-muted">SHA-256 {doc.sha256}</p>
            </Fold>
            {canDelete && (
              <div className="mx-5 mt-4 flex justify-end">
                <button className="inline-flex items-center gap-1.5 text-sm text-reject underline underline-offset-4" onClick={() => setConfirmDelete(true)}>
                  <Trash2 size={15} /> Move to trash
                </button>
              </div>
            )}
            <ConfirmDialog open={confirmDelete} title="Move this document to the trash?" danger confirmText="Move to trash"
              message={<p>{doc.reference || doc.filename} will be hidden from everyone. {isAdmin ? "You can restore it from the trash." : "An administrator can restore it."}</p>}
              onClose={() => setConfirmDelete(false)}
              onConfirm={async () => { try { await deleteDocument(doc.id); toast?.("Moved to the trash"); onClose(); } catch (e) { toast?.(errorMessage(e)); } }} />
          </>
        )}
      </aside>
    </>
  );
}
