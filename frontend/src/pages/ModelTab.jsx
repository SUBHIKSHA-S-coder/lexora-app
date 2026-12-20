import { CircleAlert, CircleCheck, CircleMinus, FileText, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import DataTable, { Segmented } from "../components/DataTable";
import { ConfirmDialog, Modal } from "../components/Dialog";
import { Spinner } from "../components/motion";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import { errorMessage } from "../services/api";
import {
  acceptExample, acceptExamples, activateVersion, modelStatus, modelVersion, modelVersions, rejectExample, retrainModel,
  trainingExamples,
} from "../services/modelService";
import { fmtDateTime, timeAgo, typeLabel } from "../utils/format";

/**
 * Settings -> Model: learning from reviewers.
 * Reviewers' type corrections queue here -> another admin accepts them -> Retrain builds a candidate in the
 * background -> the gate report says whether it may be activated -> an admin activates it (or rolls back).
 */
const pct = (x) => (x == null ? "-" : `${(x * 100).toFixed(1)}%`);

const STATUS = {
  active: ["Live", "bg-[#E6F4EC] text-approve"],
  candidate: ["Ready to activate", "bg-[#E8EEFC] text-accent"],
  failed: ["Checks failed", "bg-[#FBE9EC] text-reject"],
  error: ["Training error", "bg-[#FBE9EC] text-reject"],
  training: ["Training…", "bg-[#FFF4E0] text-escalate"],
  retired: ["Previous", "bg-paper text-muted"],
};

function Pill({ status, live }) {
  const [label, cls] = live ? STATUS.active : STATUS[status] || [status, "bg-paper text-muted"];
  return <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>{label}</span>;
}

function Card({ title, hint, action, children }) {
  return (
    <section className="sheet p-5">
      <header className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
        <div><h2 className="text-lg font-semibold">{title}</h2>{hint && <p className="max-w-3xl text-sm text-muted">{hint}</p>}</div>
        {action}
      </header>
      {children}
    </section>
  );
}

function value(v) {
  if (v == null) return "-";
  if (typeof v === "number") return pct(v);
  if (Array.isArray(v)) return v.length ? `${v.length}: ${v.join(", ")}` : "none";
  if (typeof v === "object" && "decision" in v) return `decisions ${pct(v.decision)}, types ${pct(v.type)}, ${v.risky_approved} risky approved`;
  return JSON.stringify(v);
}

function CheckRow({ c }) {
  const Icon = c.passed === true ? CircleCheck : c.passed === false ? CircleAlert : CircleMinus;
  const tone = c.passed === true ? "text-approve" : c.passed === false ? "text-reject" : "text-muted";
  const changes = c.name.startsWith("What changes");
  return (
    <li className="grid grid-cols-[20px_1fr] gap-3 border-b border-rule py-3 last:border-0">
      <Icon size={18} className={`mt-0.5 ${tone}`} aria-label={c.passed === true ? "passed" : c.passed === false ? "failed" : "information"} />
      <div className="grid gap-1 text-sm">
        <span className="font-medium">{c.name}</span>
        <span className="text-muted">{c.rule}</span>
        {changes ? (
          c.candidate?.length > 0 && <ul className="list-disc pl-5 text-xs text-muted">{c.candidate.map((x) => <li key={x}>{x}</li>)}</ul>
        ) : (
          <span className="tabular-nums">New version: {value(c.candidate)}<br />Live model: {value(c.parent)}</span>
        )}
      </div>
    </li>
  );
}

function Report({ v }) {
  const r = v.report || {};
  const gate = r.gate;
  return (
    <div className="grid max-h-[70vh] gap-5 overflow-y-auto pr-1 text-sm">
      {v.error && <p className="rounded-lg border border-reject/20 bg-[#FDF1F3] px-3 py-2 text-reject">{v.error}</p>}
      {r.note && <p className="text-muted">{r.note}</p>}
      {gate && (
        <p className={`rounded-lg px-3 py-2 font-medium ${gate.passed ? "bg-[#EEF8F2] text-approve" : "bg-[#FDF1F3] text-reject"}`}>
          {gate.passed ? "All checks passed. An administrator may activate this version." : "At least one check failed. This version cannot be activated."}
        </p>
      )}
      {r.warnings?.length > 0 && (
        <div className="rounded-lg border border-escalate/30 bg-[#FFF8EC] px-3 py-2">
          {r.warnings.map((w) => <p key={w}>{w}</p>)}
          {r.contradicting_examples?.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-xs text-muted">
              {r.contradicting_examples.slice(0, 10).map((e) => (
                <li key={e.example_id}>Example #{e.example_id} (document #{e.document_id}): labelled {typeLabel(e.label)}, the live model says {typeLabel(e.model_says)} at {pct(e.model_confidence)}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {gate && <section><h3 className="mb-1 font-semibold">Checks against the live model ({r.parent})</h3><ul>{gate.checks.map((c) => <CheckRow key={c.name} c={c} />)}</ul></section>}
      {r.examples && (
        <section>
          <h3 className="mb-1 font-semibold">Reviewer examples</h3>
          <p className="text-muted">
            {r.examples.accepted} accepted: {r.examples.trained_on} used for training ({r.examples.corrections} corrections, {r.examples.confirmations} confirmations), {r.examples.held_back} kept back to test on.
            {r.examples.self_accepted > 0 && ` ${r.examples.self_accepted} were accepted by the person who proposed them (two-person rule off).`}
          </p>
        </section>
      )}
      {r.training_mix && Object.keys(r.training_mix).length > 0 && (
        <section>
          <h3 className="mb-1 font-semibold">Training mix</h3>
          <p className="mb-2 text-muted">Reviewer examples come mostly from documents the model was unsure about, so each type's examples may weigh at most 25% of its base documents.</p>
          <table className="w-full text-left tabular-nums">
            <thead className="text-muted"><tr><th className="py-1 font-medium">Type</th><th className="font-medium">Base documents</th><th className="font-medium">Examples</th><th className="font-medium">Weight each</th><th className="font-medium">Share</th></tr></thead>
            <tbody>
              {Object.entries(r.training_mix).map(([t, m]) => (
                <tr key={t} className="border-t border-rule">
                  <td className="py-1">{typeLabel(t)}</td><td>{m.base_documents}</td><td>{m.examples}</td>
                  <td>{m.weight_each}{m.capped ? " (capped)" : ""}</td><td>{pct(m.examples_share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {r.test_metrics && <p className="text-muted">Test split: accuracy {pct(r.test_metrics.accuracy)}, macro F1 {pct(r.test_metrics.macro_f1)} on {r.test_metrics.test_size} documents.</p>}
    </div>
  );
}

function Queue({ me, twoPerson, onChange }) {
  const { toast } = useUI();
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState(null);
  const [selected, setSelected] = useState([]);
  const [view, setView] = useState(null);
  const load = useCallback(() => trainingExamples(status).then(setRows).catch((e) => toast(errorMessage(e))), [status, toast]);
  useEffect(() => { setRows(null); setSelected([]); load(); }, [load]);
  const own = (e) => twoPerson && e.proposed_by_id === me;

  async function act(fn, msg) {
    try { await fn(); toast(msg); setView(null); setSelected([]); load(); onChange(); } catch (e) { toast(errorMessage(e)); }
  }
  async function acceptSelected() {
    try {
      const r = await acceptExamples(selected);
      toast(`Accepted ${r.accepted.length}` + (r.skipped.length ? `, skipped ${r.skipped.length}: ${r.skipped[0].reason}` : ""));
      setSelected([]); load(); onChange();
    } catch (e) { toast(errorMessage(e)); }
  }

  return (
    <Card title="Training queue"
      hint={`Type corrections and confirmations from reviews. An example is used for training only after ${twoPerson ? "another administrator" : "an administrator"} accepts it. The stored text has e-mail addresses, phone numbers, PAN and Aadhaar numbers masked.`}
      action={status === "pending" && selected.length > 0 && <button className="btn-primary" onClick={acceptSelected}>Accept {selected.length} selected</button>}>
      <div className="mb-3"><Segmented label="Examples" value={status} onChange={setStatus} options={[["pending", "Waiting"], ["accepted", "Accepted"], ["rejected", "Rejected"]]} /></div>
      <DataTable rows={rows || []} loading={rows === null} selectable={status === "pending"} selected={selected} onSelect={setSelected}
        onRowClick={setView}
        empty={status === "pending" ? "Nothing waiting. Examples appear here when a reviewer corrects a type or confirms an unsure one." : "None yet."}
        columns={[
          { key: "doc", header: "Document", render: (e) => <span className="font-medium">{e.document_reference || e.document_filename || `#${e.document_id}`}</span> },
          { key: "change", header: "Reviewer says", render: (e) => e.kind === "correction"
            ? <span><s className="text-muted">{typeLabel(e.predicted_type)}</s> {typeLabel(e.label)}</span>
            : <span>{typeLabel(e.label)} <span className="text-muted">(confirmed)</span></span> },
          { key: "conf", header: "Model was", render: (e) => <span className="tabular-nums">{pct(e.model_confidence)} sure</span> },
          { key: "by", header: "Proposed by", render: (e) => <span>{e.proposed_by_name || "-"} <span className="text-muted">{timeAgo(e.proposed_at)}</span></span> },
          ...(status === "pending" ? [{ key: "a", header: "", render: (e) => (
            <span className="flex justify-end gap-4" onClick={(ev) => ev.stopPropagation()}>
              <button className="link text-sm disabled:no-underline disabled:opacity-40" disabled={own(e)} title={own(e) ? "Another administrator must accept your own proposal" : ""}
                onClick={() => act(() => acceptExample(e.id), "Example accepted")}>Accept</button>
              <button className="text-sm text-reject underline underline-offset-4" onClick={() => act(() => rejectExample(e.id), "Example rejected, its text deleted")}>Reject</button>
            </span>
          ) }] : [{ key: "d", header: "Decided", render: (e) => <span>{e.decided_by_name || "-"}{e.self_accepted && <span className="text-escalate"> (own proposal)</span>}{!e.has_text && <span className="text-muted"> (text deleted)</span>}</span> }]),
        ]} />
      <Modal open={!!view} width={640} title={view ? `Example from ${view.document_reference || view.document_filename}` : ""} onClose={() => setView(null)}>
        {view && (
          <div className="grid gap-3 text-sm">
            <p>{view.kind === "correction" ? `The reviewer changed the type from ${typeLabel(view.predicted_type)} to ${typeLabel(view.label)}.` : `The model was unsure (${pct(view.model_confidence)}) and the reviewer kept ${typeLabel(view.label)}.`}</p>
            {view.text_preview ? <p className="max-h-64 overflow-y-auto whitespace-pre-wrap rounded-lg bg-paper p-3 text-xs">{view.text_preview}{view.text_preview.length >= 600 ? " …" : ""}</p>
              : <p className="text-muted">The text was deleted (rejected, or older than the retention period).</p>}
            {view.status === "pending" && (
              <div className="flex justify-end gap-2">
                <button className="btn-ghost" onClick={() => act(() => rejectExample(view.id), "Example rejected, its text deleted")}>Reject</button>
                <button className="btn-primary" disabled={own(view)} title={own(view) ? "Another administrator must accept your own proposal" : ""}
                  onClick={() => act(() => acceptExample(view.id), "Example accepted")}>Accept</button>
              </div>
            )}
          </div>
        )}
      </Modal>
    </Card>
  );
}

export default function ModelTab() {
  const { user } = useAuth();
  const { toast } = useUI();
  const [st, setSt] = useState(null);
  const [versions, setVersions] = useState([]);
  const [report, setReport] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const load = useCallback(() => Promise.all([modelStatus(), modelVersions()])
    .then(([s, v]) => { setSt(s); setVersions(v); }).catch((e) => toast(errorMessage(e))), [toast]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {                                       // follow a running training until it finishes
    if (!st?.training) return undefined;
    const t = setInterval(async () => {
      const v = await modelVersion(st.training.id).catch(() => null);
      if (v && v.status !== "training") { load(); toast(v.status === "candidate" ? `${v.tag} is ready: open its report` : `${v.tag}: ${STATUS[v.status]?.[0] || v.status}`); }
    }, 3000);
    return () => clearInterval(t);
  }, [st?.training, load, toast]);

  if (!st) return <p className="text-muted">Loading…</p>;
  const live = st.live;
  const usable = Object.values(st.queue.usable_by_type || {}).reduce((a, b) => a + b, 0);
  async function retrain() {
    try { await retrainModel(); toast("Training started in the background. The live model stays as it is."); load(); } catch (e) { toast(errorMessage(e)); }
  }
  async function activate(v) {
    try { await activateVersion(v.id); toast(`${v.tag} is now live`); setReport(null); load(); } catch (e) { toast(errorMessage(e)); }
  }
  const older = (v) => new Date(v.created_at) < new Date(live.created_at);

  return (
    <div className="grid gap-5">
      <Card title="Live model"
        hint="The classifier that labels every new document. It changes only when an administrator activates a version whose checks passed."
        action={(
          <button className="btn-primary" disabled={!!st.training} onClick={retrain}
            title={usable ? "" : "No accepted examples yet: the new version would match the live one"}>
            {st.training ? <><Spinner /> Training {st.training.tag}…</> : <><RefreshCw size={16} /> Retrain</>}
          </button>
        )}>
        <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div><dt className="text-muted">Version</dt><dd className="font-medium">{live.tag}</dd></div>
          <div><dt className="text-muted">Live since</dt><dd>{live.activated_at ? `${fmtDateTime(live.activated_at)}${live.activated_by_name ? `, by ${live.activated_by_name}` : ""}` : "shipped with the app"}</dd></div>
          <div><dt className="text-muted">Test accuracy</dt><dd className="tabular-nums">{pct(live.report?.test_metrics?.accuracy)}</dd></div>
          <div><dt className="text-muted">Examples ready to train on</dt><dd className="tabular-nums">{usable} accepted, {st.queue.pending} waiting</dd></div>
        </dl>
        <p className="mt-3 text-xs text-muted">
          Two-person rule {st.two_person_rule ? "on" : "off (self-accepted examples are marked in the activity log)"}. Example text is deleted after {st.retention_days} days. Both are set in Policy.
        </p>
      </Card>

      <Queue me={user?.id} twoPerson={st.two_person_rule} onChange={load} />

      <Card title="Versions" hint="Each retrain makes a new version; nothing is deleted, so any earlier version that passed its checks can be made live again.">
        <DataTable rows={versions} onRowClick={setReport} empty="No versions yet."
          columns={[
            { key: "tag", header: "Version", render: (v) => <span className="font-medium">{v.tag}</span> },
            { key: "s", header: "Status", render: (v) => <Pill status={v.status} live={v.is_live} /> },
            { key: "c", header: "Created", render: (v) => <span>{fmtDateTime(v.created_at)}{v.created_by_name ? <span className="text-muted">, {v.created_by_name}</span> : ""}</span> },
            { key: "ex", header: "Examples", render: (v) => <span className="tabular-nums">{v.report?.examples ? v.report.examples.trained_on : "-"}</span> },
            { key: "a", header: "", render: (v) => (
              <span className="flex justify-end gap-4" onClick={(e) => e.stopPropagation()}>
                <button className="link inline-flex items-center gap-1 text-sm" onClick={() => setReport(v)}><FileText size={13} />Report</button>
                {!v.is_live && v.gate_passed && v.status !== "training" && (
                  <button className="link text-sm" onClick={() => setConfirm(v)}>{older(v) ? "Roll back to this" : "Activate"}</button>
                )}
              </span>
            ) },
          ]} />
      </Card>

      <Modal open={!!report} width={720} title={report ? `${report.tag} report` : ""} onClose={() => setReport(null)}>
        {report && <Report v={report} />}
        {report && !report.is_live && report.gate_passed && (
          <div className="mt-4 flex justify-end border-t border-rule pt-4">
            <button className="btn-accent" onClick={() => setConfirm(report)}>{older(report) ? "Roll back to this version" : "Activate this version"}</button>
          </div>
        )}
      </Modal>
      <ConfirmDialog open={!!confirm} title={confirm ? `${older(confirm) ? "Roll back to" : "Activate"} ${confirm.tag}?` : ""}
        confirmText={confirm && older(confirm) ? "Roll back" : "Activate"}
        message={<p>New documents will be classified by {confirm?.tag} within a few seconds. {live.tag} is kept and can be made live again.</p>}
        onClose={() => setConfirm(null)} onConfirm={() => activate(confirm)} />
    </div>
  );
}
