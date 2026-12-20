import { Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import DataTable from "../components/DataTable";
import { ConfirmDialog, Modal } from "../components/Dialog";
import { useUI } from "../context/UIContext";
import { errorMessage } from "../services/api";
import { createRule, deleteRule, listRules, resetRules, settingsHistory, updateRule } from "../services/authService";
import { TYPES, fmtDateTime, roleLabel, rupees } from "../utils/format";

const LEVELS = ["manager", "admin", "senior_admin"];
const DOC_TYPES = ["invoice", "contract", "report", "leave", "email"];
const money = (v) => (v == null || v === "" ? "No limit" : rupees(Number(v)));

// What each kind of rule edits. The server validates everything again; these only shape the form.
const KINDS = {
  tiers: {
    title: "Amount tiers", hint: "Invoice and contract amounts. A tier can let small amounts through or send larger ones to a level.",
    blank: { name: "", min_amount: 0, max_amount: "", auto_approve: false, required_role: "manager", enabled: true },
    fields: [["name", "Name", "text"], ["min_amount", "From (Rs.)", "money"], ["max_amount", "Up to (Rs.), empty for no limit", "money"],
      ["auto_approve", "Other rules may approve it automatically", "bool"], ["required_role", "Otherwise, who approves", "level"]],
  },
  partners: {
    title: "Vendors and partners", hint: "Matched by GSTIN or partner code in the document. Above the limit, the document goes to the chosen level.",
    blank: { name: "", partner_code: "", max_auto_amount: "", required_role: "manager", doc_types: ["invoice"], enabled: true },
    fields: [["name", "Name", "text"], ["partner_code", "GSTIN or partner code", "text"], ["max_auto_amount", "Automatic up to (Rs.), empty for never", "money"],
      ["required_role", "Above that, who approves", "level"], ["doc_types", "Applies to", "types"]],
  },
  departments: {
    title: "Departments", hint: "Documents uploaded by people in the department.",
    blank: { department_id: "", max_auto_amount: "", required_role: "manager", enabled: true },
    fields: [["department_id", "Department", "department"], ["max_auto_amount", "Automatic up to (Rs.), empty for never", "money"], ["required_role", "Above that, who approves", "level"]],
  },
  doctypes: {
    title: "Document types", hint: "Whether each type may be decided by the rules, or always needs a person.",
    fields: [["mode", "Handling", "mode"], ["use_amount_tiers", "Apply the amount tiers", "bool"], ["required_role", "Who approves when it needs a person", "level-or-default"]],
  },
};

function LevelSelect({ value, onChange, approvers, allowDefault }) {
  return (
    <select className="field" value={value || ""} onChange={(e) => onChange(e.target.value || null)}>
      {allowDefault && <option value="">The default review level</option>}
      {LEVELS.map((l) => <option key={l} value={l}>{roleLabel(l)} or above ({approvers?.[l] ?? 0} can approve)</option>)}
    </select>
  );
}

function RuleForm({ kind, value, setValue, approvers, departments }) {
  const set = (k, v) => setValue({ ...value, [k]: v });
  return KINDS[kind].fields.map(([k, label, type]) => {
    if (type === "bool") return (
      <label key={k} className="flex items-center gap-3 rounded-lg border border-rule px-3 py-2.5 text-sm">
        <input type="checkbox" checked={!!value[k]} onChange={(e) => set(k, e.target.checked)} />{label}
      </label>
    );
    const control = {
      text: <input className="field" required={k === "name" || k === "partner_code"} maxLength={120} value={value[k] || ""} onChange={(e) => set(k, e.target.value)} />,
      money: <input className="field tabular-nums" type="number" min={0} step={1000} value={value[k] ?? ""} onChange={(e) => set(k, e.target.value === "" ? null : Number(e.target.value))} />,
      level: <LevelSelect value={value[k]} onChange={(v) => set(k, v)} approvers={approvers} />,
      "level-or-default": <LevelSelect value={value[k]} onChange={(v) => set(k, v)} approvers={approvers} allowDefault />,
      department: (
        <select className="field" required value={value[k] || ""} onChange={(e) => set(k, Number(e.target.value) || "")}>
          <option value="">Choose a department</option>
          {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      ),
      mode: (
        <select className="field" value={value[k]} onChange={(e) => set(k, e.target.value)}>
          <option value="rules">Business rules decide; a person when they ask for one</option>
          <option value="always_review">Always needs a person</option>
        </select>
      ),
      types: (
        <span className="flex flex-wrap gap-2">
          {DOC_TYPES.map((t) => (
            <label key={t} className="flex items-center gap-1.5 rounded-full border border-rule px-3 py-1 text-sm">
              <input type="checkbox" checked={(value.doc_types || []).includes(t)}
                onChange={(e) => set("doc_types", e.target.checked ? [...(value.doc_types || []), t] : value.doc_types.filter((x) => x !== t))} />{TYPES[t]}
            </label>
          ))}
        </span>
      ),
    }[type];
    return <label key={k} className="grid gap-1"><span className="label">{label}</span>{control}</label>;
  });
}

function summary(kind, r) {
  if (kind === "tiers") return `${money(r.min_amount)} to ${money(r.max_amount)}: ${r.auto_approve ? "may be approved automatically" : `${roleLabel(r.required_role)} or above`}`;
  if (kind === "partners") return `${r.partner_code}, automatic up to ${money(r.max_auto_amount)}, then ${roleLabel(r.required_role)}; ${(r.doc_types || []).map((t) => TYPES[t]).join(", ")}`;
  if (kind === "departments") return `Automatic up to ${money(r.max_auto_amount)}, then ${roleLabel(r.required_role)}`;
  return r.mode === "always_review" ? `Always a person (${r.required_role ? roleLabel(r.required_role) : "default level"})` : `Business rules${r.use_amount_tiers ? " and amount tiers" : ""}`;
}

function RuleSection({ kind, rows, approvers, departments, reload }) {
  const { toast } = useUI();
  const k = KINDS[kind];
  const [edit, setEdit] = useState(null);           // "new" | rule
  const [form, setForm] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const fixed = kind === "doctypes";                // one per type: edited, never added or removed

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const { id, updated_at, department_name, doc_type, ...body } = form;   // only the editable fields are sent
      if (edit === "new") await createRule(kind, body); else await updateRule(kind, edit.id, body);
      toast(edit === "new" ? "Rule added. It applies to the next document." : "Rule saved. It applies to the next document.");
      setEdit(null); reload();
    } catch (err) { toast(errorMessage(err)); } finally { setBusy(false); }
  }
  async function toggle(r) {
    try { await updateRule(kind, r.id, { enabled: !r.enabled }); toast(r.enabled ? "Rule turned off" : "Rule turned on"); reload(); } catch (err) { toast(errorMessage(err)); }
  }
  const name = (r) => (kind === "departments" ? r.department_name : kind === "doctypes" ? TYPES[r.doc_type] : r.name);

  return (
    <section className="sheet p-5">
      <header className="mb-3 flex flex-wrap items-baseline justify-between gap-3">
        <div><h2 className="text-lg font-semibold">{k.title}</h2><p className="text-sm text-muted">{k.hint}</p></div>
        {!fixed && <button className="btn-ghost" onClick={() => { setEdit("new"); setForm({ ...k.blank }); }}><Plus size={15} /> Add</button>}
      </header>
      <DataTable rows={rows} empty="No rules of this kind yet." columns={[
        { key: "n", header: "Rule", render: (r) => <span className={r.enabled ? "font-medium" : "font-medium text-muted line-through"}>{name(r)}</span> },
        { key: "s", header: "What it does", nowrap: false, render: (r) => <span className={r.enabled ? "" : "text-muted"}>{summary(kind, r)}</span> },
        { key: "e", header: "On", render: (r) => (
          <label className="inline-flex items-center gap-2 text-sm"><input type="checkbox" checked={r.enabled} onChange={() => toggle(r)} aria-label={`${r.enabled ? "Turn off" : "Turn on"} ${name(r)}`} />{r.enabled ? "On" : "Off"}</label>
        ) },
        { key: "a", header: "", render: (r) => (
          <span className="flex justify-end gap-4 text-sm">
            <button className="link inline-flex items-center gap-1" onClick={() => { setEdit(r); setForm({ ...r }); }}><Pencil size={13} />Edit</button>
            {!fixed && <button className="inline-flex items-center gap-1 text-reject underline underline-offset-4" onClick={() => setDel(r)}><Trash2 size={13} />Remove</button>}
          </span>
        ) },
      ]} />
      <Modal open={!!edit} title={edit === "new" ? `Add to ${k.title.toLowerCase()}` : `Edit ${edit ? name(edit) : ""}`} onClose={() => setEdit(null)} width={520}>
        {form && (
          <form onSubmit={save} className="grid gap-3">
            <RuleForm kind={kind} value={form} setValue={setForm} approvers={approvers} departments={departments} />
            <div className="mt-2 flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button>
              <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : edit === "new" ? "Add rule" : "Save rule"}</button>
            </div>
          </form>
        )}
      </Modal>
      <ConfirmDialog open={!!del} title={`Remove ${del ? name(del) : ""}?`} danger confirmText="Remove rule"
        message={<p>Documents already decided keep their decision. New documents will no longer use this rule. To pause it instead, turn it off.</p>}
        onClose={() => setDel(null)} onConfirm={async () => { try { await deleteRule(kind, del.id); toast("Rule removed"); reload(); } catch (e) { toast(errorMessage(e)); } }} />
    </section>
  );
}

export function SettingsHistory() {
  const [rows, setRows] = useState(null);
  useEffect(() => { settingsHistory(100).then(setRows).catch(() => setRows([])); }, []);
  return (
    <section className="sheet p-5">
      <h2 className="text-lg font-semibold">Change history</h2>
      <p className="mb-3 text-sm text-muted">Every change to the policy and the approval rules, newest first.</p>
      <DataTable rows={rows || []} loading={!rows} empty="No changes yet." columns={[
        { key: "t", header: "When", render: (r) => fmtDateTime(r.timestamp) },
        { key: "a", header: "Administrator", render: (r) => r.admin || "System" },
        { key: "w", header: "What", render: (r) => r.action.replace(/^settings\.|^rules\./, "").replace(/[._]/g, " ") },
        { key: "c", header: "Change", nowrap: false, render: (r) => (r.changes.length
          ? <ul className="grid gap-0.5 text-[13px]">{r.changes.map((c, i) => <li key={i}><b className="font-medium">{c.field.replace(/_/g, " ")}</b>: <span className="text-muted line-through">{c.old}</span> to <span>{c.new}</span></li>)}</ul>
          : <span className="text-muted">-</span>) },
      ]} />
    </section>
  );
}

/** Approval rules (admin). Rules can only send a document to a person or raise the approval level. */
export default function RulesTab({ departments }) {
  const { toast } = useUI();
  const [data, setData] = useState(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const reload = useCallback(() => listRules().then(setData).catch((e) => toast(errorMessage(e))), [toast]);
  useEffect(() => { reload(); }, [reload]);
  if (!data) return <p className="text-muted">Loading approval rules…</p>;
  return (
    <div className="grid gap-5">
      <section className="sheet flex flex-wrap items-center gap-x-8 gap-y-3 p-5">
        <p className="max-w-[62ch] flex-1 text-sm">
          Rules decide <b>who</b> approves. They can send a document to a person or raise the approval level; they never approve
          anything on their own, and a confident classification never approves a document a rule sent to a person.
          Amount tiers apply only when they are switched on under Policy.
        </p>
        <dl className="flex gap-6 text-sm">
          {LEVELS.map((l) => <div key={l}><dt className="text-muted">{roleLabel(l)} or above</dt><dd className="text-lg font-semibold tabular-nums">{data.approvers?.[l] ?? 0}</dd></div>)}
        </dl>
        <button className="btn-ghost" onClick={() => setConfirmReset(true)}>Reset to the examples</button>
      </section>
      {Object.keys(KINDS).map((kind) => (
        <RuleSection key={kind} kind={kind} rows={data[kind] || []} approvers={data.approvers} departments={departments} reload={reload} />
      ))}
      <SettingsHistory />
      <ConfirmDialog open={confirmReset} title="Reset the approval rules?" danger confirmText="Reset rules" typeToConfirm="reset"
        message={<p>All tiers, partner and department rules are replaced by the three example tiers, and every document type goes back to the business rules. The change is recorded in the history.</p>}
        onClose={() => setConfirmReset(false)}
        onConfirm={async () => { try { await resetRules(); toast("Approval rules reset"); reload(); } catch (e) { toast(errorMessage(e)); } }} />
    </div>
  );
}
