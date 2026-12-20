import { getTheme, setTheme } from "../utils/theme";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { PasswordInput } from "../components/AuthBits";
import DataTable, { Segmented } from "../components/DataTable";
import { ConfirmDialog, Modal } from "../components/Dialog";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import useServerTable from "../hooks/useServerTable";
import { errorMessage } from "../services/api";
import {
  adminResetPassword, changePassword, createDepartment, createUser, deleteDepartment, getPolicy, listDepartments, listUsers,
  loginHistory, mySessions, resetPolicy, revokeSession, savePolicy, setUserActive, updateDepartment, updateUser,
} from "../services/authService";
import { ROLES, device, fmtDate, fmtDateTime, roleLabel, rupees, timeAgo } from "../utils/format";
import { loginColumns } from "./Activity";
import ModelTab from "./ModelTab";
import RulesTab from "./RulesTab";

function Card({ title, hint, children, className = "", action }) {
  return (
    <section className={`sheet p-5 ${className}`}>
      <header className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
        <div><h2 className="text-lg font-semibold">{title}</h2>{hint && <p className="text-sm text-muted">{hint}</p>}</div>
        {action}
      </header>
      {children}
    </section>
  );
}

// ── Appearance: screen theme and assistant language (stored in this browser) ─────
function AppearanceCard() {
  const [theme, setThemeState] = useState(getTheme);
  const [lang, setLang] = useState(() => { try { return localStorage.getItem("lexora-chat-lang") === "ta" ? "ta" : "en"; } catch { return "en"; } });
  return (
    <Card title="Appearance" hint="Saved in this browser.">
      <div className="grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm font-medium">Screen</span>
          <Segmented label="Screen theme" value={theme} onChange={(v) => { setTheme(v); setThemeState(v); }} options={[["light", "White"], ["dark", "Dark"]]} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm font-medium">Assistant language</span>
          <Segmented label="Assistant language" value={lang}
            onChange={(v) => { try { localStorage.setItem("lexora-chat-lang", v); } catch { /* not kept */ } setLang(v); }}
            options={[["en", "English"], ["ta", "தமிழ்"]]} />
        </div>
      </div>
    </Card>
  );
}

// ── Account ──────────────────────────────────────────────────────────────────
function AccountTab() {
  const { user } = useAuth();
  const { toast } = useUI();
  const [pw, setPw] = useState({ current: "", next: "" });
  async function save(e) {
    e.preventDefault();
    try {
      await changePassword(pw.current, pw.next);
      setPw({ current: "", next: "" });
      toast("Password changed. Your other devices have been signed out.");
    } catch (err) { toast(errorMessage(err)); }
  }
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card title="Profile">
        <dl className="grid grid-cols-[140px_1fr] gap-y-2.5 text-sm">
          <dt className="text-muted">Name</dt><dd>{user.name}</dd>
          <dt className="text-muted">Email</dt><dd>{user.email}</dd>
          <dt className="text-muted">Role</dt><dd>{roleLabel(user.role)}</dd>
          <dt className="text-muted">Department</dt><dd>{user.department?.name || "-"}</dd>
          <dt className="text-muted">Member since</dt><dd>{fmtDate(user.created_at)}</dd>
        </dl>
      </Card>
      <AppearanceCard />
      <Card title="Change password" hint="Signing in elsewhere will stop working until you sign in again with the new password.">
        <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
          <div><label className="label" htmlFor="cur">Current password</label><PasswordInput id="cur" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></div>
          <div><label className="label" htmlFor="new">New password</label><PasswordInput id="new" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} minLength={8} autoComplete="new-password" /></div>
          <div className="sm:col-span-2"><button className="btn-primary">Change password</button></div>
        </form>
      </Card>
    </div>
  );
}

// ── Security: sessions + own sign-ins ────────────────────────────────────────
function SecurityTab() {
  const { user } = useAuth();
  const { toast } = useUI();
  const [sessions, setSessions] = useState([]);
  const load = useCallback(() => mySessions().then(setSessions).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  const t = useServerTable((p) => loginHistory({ ...p, user_id: user.id }), { initialSort: "-created_at", pageSize: 10 });
  return (
    <div className="grid gap-5">
      <Card title="Signed-in devices" hint="Sessions are stored on the server; ending one signs that device out immediately.">
        <ul className="divide-y divide-[#EEF1F5]">
          {sessions.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <span>
                <b className="font-medium">{device(s.user_agent)}</b>{s.current && <span className="ml-2 rounded-full bg-[#E3F4EB] px-2 py-0.5 text-xs font-semibold text-approve">This device</span>}
                <span className="block text-muted">{s.ip_address || "unknown IP"}, signed in {fmtDateTime(s.created_at)}, last active {timeAgo(s.last_used_at)}</span>
              </span>
              {!s.current && <button className="text-sm text-reject underline underline-offset-4" onClick={async () => { await revokeSession(s.id); toast("Session ended"); load(); }}>Sign out this device</button>}
            </li>
          ))}
          {!sessions.length && <li className="py-3 text-sm text-muted">No active sessions.</li>}
        </ul>
      </Card>
      <section>
        <h2 className="mb-3 text-lg font-semibold">Your sign-in history</h2>
        <DataTable columns={loginColumns(false)} rows={t.rows} total={t.total} page={t.page} pageSize={t.pageSize}
          onPage={t.setPage} sort={t.sort} onSort={t.setSort} loading={t.loading} empty="No sign-ins yet." />
        <p className="mt-2 text-sm text-muted">Don't recognise an entry? Change your password and sign out the other devices.</p>
      </section>
    </div>
  );
}

// ── Policy (admin) ───────────────────────────────────────────────────────────
const POLICY_GROUPS = [
  ["Classification confidence", [["high_confidence", "Rules may decide at or above", "number", 0.01], ["low_confidence", "A person classifies below", "number", 0.01],
    ["escalation_risk_score", "Always escalate at risk score", "number", 1], ["review_sla_minutes", "Review deadline (minutes)", "number", 1]]],
  ["Business rules", [["invoice_auto_approve_limit", "Invoice auto-approval limit (Rs.)", "number", 1000], ["contract_max_term_months", "Longest contract term (months)", "number", 1],
    ["contract_max_annual_value", "Contract value per year (Rs.)", "number", 10000], ["leave_max_auto_days", "Leave approved automatically up to (days)", "number", 1],
    ["sick_leave_cert_after_days", "Sick leave needs a certificate after (days)", "number", 1], ["report_variance_limit_pct", "Report variance limit (%)", "number", 0.5],
    ["report_attrition_limit_pct", "Attrition limit (%)", "number", 0.5], ["audit_findings_limit", "Audit findings that need management", "number", 1],
    ["inventory_reorder_limit", "Items below reorder level that need review", "number", 1]]],
  ["Sign-in security", [["max_failed_logins", "Wrong passwords before the account locks", "number", 1], ["lockout_minutes", "Lock lasts (minutes)", "number", 1],
    ["reset_token_minutes", "Password-reset link valid for (minutes)", "number", 5]]],
  ["Automatic decisions", [["auto_approve_enabled", "The agents may approve documents automatically", "bool"],
    ["auto_reject_enabled", "The agents may reject documents automatically", "bool"],
    ["mandatory_review", "Every document needs a person (nothing is decided automatically)", "bool"],
    ["amount_tiers_enabled", "Use the amount tiers from Approval rules", "bool"],
    ["default_review_role", "Escalated documents go to", "level"]]],
  ["Notifications", [["notify_owner_on_decision", "Tell the uploader when their document is decided", "bool"],
    ["notify_reviewer_on_escalation", "Tell the reviewer when a document is assigned to them", "bool"]]],
  ["Uploads", [["max_upload_mb", "Largest file (MB)", "number", 1], ["allowed_formats", "Accepted formats", "formats"]]],
  ["Features", [["allow_self_registration", "Employees may create their own accounts", "bool"], ["sample_data_tools", "Show 'Process sample files' to administrators", "bool"]]],
  ["Learning from reviewers", [["training_two_person_rule", "Another administrator must accept a training example", "bool"],
    ["training_text_retention_days", "Delete example text after (days)", "number", 1]]],
];

function PolicyTab() {
  const { toast } = useUI();
  const [saved, setSaved] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  useEffect(() => { getPolicy().then((p) => { setSaved(p.values); setForm(p.values); }).catch((e) => toast(errorMessage(e))); }, [toast]);
  if (!form) return <p className="text-muted">Loading policy…</p>;
  const changed = Object.keys(form).filter((k) => JSON.stringify(form[k]) !== JSON.stringify(saved[k]));
  async function save() {
    setBusy(true);
    try {
      const r = await savePolicy(Object.fromEntries(changed.map((k) => [k, form[k]])));
      setSaved(r.values); setForm(r.values);
      toast(r.changed.length ? `Saved ${r.changed.length} change${r.changed.length > 1 ? "s" : ""}. They apply to the next document.` : "Nothing changed");
    } catch (e) { toast(errorMessage(e)); } finally { setBusy(false); }
  }
  return (
    <div className="grid gap-5">
      {POLICY_GROUPS.map(([title, fields]) => (
        <Card key={title} title={title}>
          <div className="grid gap-x-6 gap-y-4 md:grid-cols-2 xl:grid-cols-3">
            {fields.map(([k, label, type, step]) => (
              type === "level" ? (
                <label key={k}>
                  <span className="label">{label}</span>
                  <select className={`field ${form[k] !== saved[k] ? "!border-escalate" : ""}`} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                    {["manager", "admin", "senior_admin"].map((r) => <option key={r} value={r}>{ROLES[r].label} or above</option>)}
                  </select>
                </label>
              ) : type === "formats" ? (
                <fieldset key={k} className="md:col-span-2">
                  <legend className="label">{label}</legend>
                  <span className="flex flex-wrap gap-2">
                    {[".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"].map((f) => (
                      <label key={f} className="flex items-center gap-1.5 rounded-full border border-rule px-3 py-1 text-sm">
                        <input type="checkbox" checked={(form[k] || []).includes(f)}
                          onChange={(e) => setForm({ ...form, [k]: e.target.checked ? [...(form[k] || []), f] : form[k].filter((x) => x !== f) })} />{f}
                      </label>
                    ))}
                  </span>
                </fieldset>
              ) : type === "bool" ? (
                <label key={k} className="flex items-center gap-3 rounded-lg border border-rule px-3 py-2.5">
                  <input type="checkbox" checked={!!form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.checked })} />
                  <span className="text-sm">{label}</span>
                </label>
              ) : (
                <label key={k}>
                  <span className="label">{label}</span>
                  <input className={`field tabular-nums ${form[k] !== saved[k] ? "!border-escalate" : ""}`} type="number" step={step} value={form[k]}
                    onChange={(e) => setForm({ ...form, [k]: e.target.value === "" ? "" : Number(e.target.value) })} />
                  {["invoice_auto_approve_limit", "contract_max_annual_value"].includes(k) ? <span className="mt-1 block text-xs text-muted">{rupees(Number(form[k]) || 0)}</span> : null}
                </label>
              )
            ))}
          </div>
        </Card>
      ))}
      <div className={`sticky bottom-4 z-10 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl bg-ink px-5 py-3 text-white shadow-2xl lg:mr-52 ${changed.length ? "" : "hidden"}`}>
        <span className="flex gap-2">
          <button className="rounded-lg px-4 py-2 text-sm underline underline-offset-4 disabled:opacity-40" disabled={!changed.length} onClick={() => setForm(saved)}>Discard</button>
          <button className="btn-accent" disabled={!changed.length || busy} onClick={save}>{busy ? "Saving…" : "Save policy"}</button>
        </span>
        <span className="text-sm">{changed.length} unsaved change{changed.length > 1 ? "s" : ""}. Every change is recorded in the activity log.</span>
      </div>
      <div className="flex justify-end">
        <button className="btn-ghost" onClick={() => setConfirmReset(true)}>Reset policy to defaults</button>
      </div>
      <ConfirmDialog open={confirmReset} title="Reset the whole policy?" danger confirmText="Reset policy" typeToConfirm="reset"
        message={<p>Every threshold, limit and switch on this page goes back to the value Lexora ships with. Approval rules are not changed. Each changed value is recorded in the history.</p>}
        onClose={() => setConfirmReset(false)}
        onConfirm={async () => { try { const r = await resetPolicy(); setSaved(r.values); setForm(r.values); toast(r.changed.length ? `Reset ${r.changed.length} value${r.changed.length > 1 ? "s" : ""}` : "Already at the defaults"); } catch (e) { toast(errorMessage(e)); } }} />
    </div>
  );
}

// ── Users (admin) ────────────────────────────────────────────────────────────
function UsersTab({ departments }) {
  const { user: me } = useAuth();
  const { toast } = useUI();
  const t = useServerTable(listUsers, { initialFilters: { q: "", role: "", active: "" }, initialSort: "name", pageSize: 25 });
  const [edit, setEdit] = useState(null);
  const [pwFor, setPwFor] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const blank = { name: "", email: "", password: "", role: "employee", department_id: "" };
  const [form, setForm] = useState(blank);
  const [pw, setPw] = useState("");

  async function saveUser(e) {
    e.preventDefault();
    try {
      if (edit === "new") {
        await createUser({ ...form, department_id: form.department_id ? Number(form.department_id) : null });
        toast(`${form.name} can now sign in`);
      } else {
        await updateUser(edit.id, { name: form.name, role: form.role, department_id: form.department_id ? Number(form.department_id) : null });
        toast("User updated");
      }
      setEdit(null); t.reload();
    } catch (err) { toast(errorMessage(err)); }
  }
  const columns = [
    { key: "name", header: "Name", sortKey: "name", render: (u) => <><span className="font-medium">{u.name}</span><span className="block text-xs text-muted">{u.email}</span></> },
    { key: "role", header: "Role", sortKey: "role", render: (u) => roleLabel(u.role) },
    { key: "dep", header: "Department", render: (u) => u.department?.name || "-" },
    { key: "last", header: "Last sign-in", sortKey: "last_login_at", render: (u) => (u.last_login_at ? timeAgo(u.last_login_at) : "Never") },
    { key: "status", header: "Status", render: (u) => <span className={`rounded-full px-2.5 py-0.5 text-[12.5px] font-semibold ${u.is_active ? "bg-[#E3F4EB] text-approve" : "bg-[#EEEFF2] text-pending"}`}>{u.is_active ? "Active" : "Deactivated"}</span> },
    { key: "actions", header: "", render: (u) => (
      <span className="flex justify-end gap-4 text-sm">
        <button className="link" onClick={() => { setEdit(u); setForm({ name: u.name, email: u.email, role: u.role, department_id: u.department?.id || "", password: "" }); }}>Edit</button>
        <button className="link" onClick={() => { setPwFor(u); setPw(""); }}>Set password</button>
        {u.id !== me.id && <button className={`underline underline-offset-4 ${u.is_active ? "text-reject" : "text-approve"}`} onClick={() => setConfirm(u)}>{u.is_active ? "Deactivate" : "Activate"}</button>}
      </span>
    ) },
  ];
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <input className="field !w-72" placeholder="Search name or email" value={t.filters.q} onChange={(e) => t.setFilter("q", e.target.value)} aria-label="Search users" />
        <Segmented label="Role" value={t.filters.role} onChange={(v) => t.setFilter("role", v)} options={[["", "All roles"], ["employee", "Employees"], ["manager", "Managers"], ["admin", "Administrators"], ["senior_admin", "Senior"]]} />
        <Segmented label="Status" value={t.filters.active} onChange={(v) => t.setFilter("active", v)} options={[["", "Any status"], ["true", "Active"], ["false", "Deactivated"]]} />
        <button className="btn-primary ml-auto" onClick={() => { setEdit("new"); setForm(blank); }}><Plus size={16} /> Add user</button>
      </div>
      <DataTable columns={columns} rows={t.rows} total={t.total} page={t.page} pageSize={t.pageSize} onPage={t.setPage} onPageSize={t.setPageSize}
        sort={t.sort} onSort={t.setSort} loading={t.loading} empty="No users match." />

      <Modal open={!!edit} title={edit === "new" ? "Add user" : `Edit ${edit?.name || ""}`} onClose={() => setEdit(null)}>
        <form onSubmit={saveUser} className="grid gap-3">
          <label><span className="label">Full name</span><input className="field" required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          {edit === "new" && <label><span className="label">Work email</span><input className="field" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>}
          {edit === "new" && <div><label className="label" htmlFor="np">Temporary password</label><PasswordInput id="np" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} minLength={8} autoComplete="new-password" /></div>}
          <div className="grid grid-cols-2 gap-3">
            <label><span className="label">Role</span><select className="field" value={form.role} disabled={edit !== "new" && edit?.id === me.id} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {Object.entries(ROLES).filter(([r]) => r !== "senior_admin" || me.role === "senior_admin" || form.role === "senior_admin").map(([r, x]) => <option key={r} value={r} disabled={r === "senior_admin" && me.role !== "senior_admin"}>{x.label}</option>)}
            </select></label>
            <label><span className="label">Department</span><select className="field" value={form.department_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}><option value="">None</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
          </div>
          <p className="text-sm text-muted">{{ employee: "Uploads documents and follows their own.", manager: "Also sees and decides manager-level documents of their department, never their own.", admin: "Runs the system and decides documents up to the administrator level.", senior_admin: "Also decides the highest level and is the only role that can grant or change senior administrator accounts." }[form.role]}</p>
          <div className="mt-2 flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button><button className="btn-primary">{edit === "new" ? "Create user" : "Save changes"}</button></div>
        </form>
      </Modal>
      <Modal open={!!pwFor} title={`Set a new password for ${pwFor?.name || ""}`} onClose={() => setPwFor(null)}>
        <form className="grid gap-3" onSubmit={async (e) => { e.preventDefault(); try { await adminResetPassword(pwFor.id, pw); toast(`Password set. ${pwFor.name} was signed out everywhere.`); setPwFor(null); } catch (err) { toast(errorMessage(err)); } }}>
          <div><label className="label" htmlFor="apw">New password</label><PasswordInput id="apw" value={pw} onChange={(e) => setPw(e.target.value)} minLength={8} autoComplete="new-password" /></div>
          <p className="text-sm text-muted">Share it securely. Their open sessions end immediately.</p>
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setPwFor(null)}>Cancel</button><button className="btn-primary">Set password</button></div>
        </form>
      </Modal>
      <ConfirmDialog open={!!confirm} title={confirm?.is_active ? `Deactivate ${confirm?.name}?` : `Activate ${confirm?.name}?`} danger={confirm?.is_active}
        confirmText={confirm?.is_active ? "Deactivate" : "Activate"}
        message={confirm?.is_active ? <p>They will be signed out everywhere and can't sign in until reactivated. Their documents and history are kept.</p> : <p>They will be able to sign in again.</p>}
        onClose={() => setConfirm(null)}
        onConfirm={async () => { try { await setUserActive(confirm.id, !confirm.is_active); t.reload(); } catch (e) { toast(errorMessage(e)); } }} />
    </div>
  );
}

// ── Departments (admin) ──────────────────────────────────────────────────────
function DepartmentsTab({ departments, reload }) {
  const { toast } = useUI();
  const [edit, setEdit] = useState(null);
  const [form, setForm] = useState({ name: "", description: "" });
  const [del, setDel] = useState(null);
  async function save(e) {
    e.preventDefault();
    try {
      if (edit === "new") await createDepartment(form); else await updateDepartment(edit.id, form);
      toast(edit === "new" ? "Department added" : "Department updated");
      setEdit(null); reload();
    } catch (err) { toast(errorMessage(err)); }
  }
  return (
    <Card title="Departments" hint="Used to organise users and filter reports." action={<button className="btn-primary" onClick={() => { setEdit("new"); setForm({ name: "", description: "" }); }}><Plus size={16} /> Add department</button>}>
      <DataTable rows={departments} columns={[
        { key: "name", header: "Name", render: (d) => <span className="font-medium">{d.name}</span> },
        { key: "description", header: "Description", nowrap: false, render: (d) => <span className="text-muted">{d.description || "-"}</span> },
        { key: "users", header: "Users", render: (d) => <span className="tabular-nums">{d.users}</span> },
        { key: "a", header: "", render: (d) => (
          <span className="flex justify-end gap-4">
            <button className="link inline-flex items-center gap-1 text-sm" onClick={() => { setEdit(d); setForm({ name: d.name, description: d.description || "" }); }}><Pencil size={13} />Rename</button>
            <button className="inline-flex items-center gap-1 text-sm text-reject underline underline-offset-4 disabled:opacity-40" disabled={d.users > 0} title={d.users ? "Move its users first" : ""} onClick={() => setDel(d)}><Trash2 size={13} />Remove</button>
          </span>
        ) },
      ]} empty="No departments yet." />
      <Modal open={!!edit} title={edit === "new" ? "Add department" : `Rename ${edit?.name || ""}`} onClose={() => setEdit(null)}>
        <form onSubmit={save} className="grid gap-3">
          <label><span className="label">Name</span><input className="field" required minLength={2} maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label><span className="label">Description</span><input className="field" maxLength={255} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
          <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setEdit(null)}>Cancel</button><button className="btn-primary">Save</button></div>
        </form>
      </Modal>
      <ConfirmDialog open={!!del} title={`Remove ${del?.name}?`} danger confirmText="Remove department" message={<p>No users belong to it. This can't be undone.</p>}
        onClose={() => setDel(null)} onConfirm={async () => { try { await deleteDepartment(del.id); reload(); } catch (e) { toast(errorMessage(e)); } }} />
    </Card>
  );
}

export default function Settings() {
  const { isAdmin } = useAuth();
  const [tab, setTab] = useState("account");
  const [departments, setDepartments] = useState([]);
  const reloadDeps = useCallback(() => listDepartments().then(setDepartments).catch(() => {}), []);
  useEffect(() => { if (isAdmin) reloadDeps(); }, [isAdmin, reloadDeps]);
  const tabs = [["account", "Account"], ["security", "Security"], ...(isAdmin ? [["policy", "Policy"], ["rules", "Approval rules"], ["model", "Model"], ["users", "Users"], ["departments", "Departments"]] : [])];
  return (
    <div className="grid gap-5">
      <Segmented label="Settings section" value={tab} onChange={setTab} options={tabs} />
      {tab === "account" && <AccountTab />}
      {tab === "security" && <SecurityTab />}
      {tab === "policy" && isAdmin && <PolicyTab />}
      {tab === "rules" && isAdmin && <RulesTab departments={departments} />}
      {tab === "model" && isAdmin && <ModelTab />}
      {tab === "users" && isAdmin && <UsersTab departments={departments} />}
      {tab === "departments" && isAdmin && <DepartmentsTab departments={departments} reload={reloadDeps} />}
    </div>
  );
}
