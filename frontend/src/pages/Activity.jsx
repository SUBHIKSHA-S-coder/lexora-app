import { Download, Search } from "lucide-react";
import { useState } from "react";
import DataTable, { Segmented } from "../components/DataTable";
import StatCard, { StatStrip } from "../components/StatCard";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import useServerTable from "../hooks/useServerTable";
import { activityLog, loginHistory, loginStats } from "../services/authService";
import { LOGIN_REASONS, actionLabel, device, downloadCsv, duration, fmtDateTime } from "../utils/format";

const PERIODS = [["1", "24 h"], ["7", "7 days"], ["30", "30 days"], ["", "All time"]];
const CATEGORIES = [["", "All activity"], ["auth", "Sign-in & passwords"], ["documents", "Documents"], ["review", "Reviews"],
  ["workflow", "Agents"], ["users", "Users"], ["settings", "Settings"], ["security", "Access denied"], ["chatbot", "Assistant"]];

function SearchBox({ value, onChange, placeholder }) {
  return (
    <label className="flex min-w-56 flex-1 items-center gap-2 rounded-lg border border-rule bg-sheet px-3 transition-[border-color,box-shadow] focus-within:border-accent focus-within:shadow-[0_0_0_4px_rgb(37_87_214/.12)]">
      <Search size={17} className="text-muted" />
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label="Search" className="w-full bg-transparent py-2.5 outline-none" />
    </label>
  );
}

export function LoginResult({ row }) {
  return row.success
    ? <span className="inline-flex items-center gap-1.5 rounded-full bg-[#E3F4EB] px-2.5 py-0.5 text-[12.5px] font-semibold text-approve"><i className="h-[7px] w-[7px] rounded-full bg-current" />Signed in</span>
    : <span className="inline-flex items-center gap-1.5 rounded-full bg-[#FBE5E9] px-2.5 py-0.5 text-[12.5px] font-semibold text-reject"><i className="h-[7px] w-[7px] rounded-full bg-current" />{LOGIN_REASONS[row.reason] || "Failed"}</span>;
}

export const loginColumns = (showUser = true) => [
  { key: "when", header: "When", sortKey: "created_at", render: (r) => fmtDateTime(r.created_at) },
  showUser && { key: "account", header: "Account", render: (r) => <><span className="font-medium">{r.user_name || "Unknown"}</span><span className="block text-xs text-muted">{r.email}</span></> },
  { key: "portal", header: "Sign-in page", render: (r) => (r.portal === "admin" ? "Administrator" : "Employee") },
  { key: "result", header: "Result", render: (r) => <LoginResult row={r} /> },
  { key: "ip", header: "IP address", render: (r) => <span className="font-mono text-[13px] text-muted">{r.ip_address || "-"}</span> },
  { key: "device", header: "Device", render: (r) => device(r.user_agent) },
  { key: "session", header: "Session", render: (r) => <span className="text-muted">{!r.success ? "-" : r.logout_at ? `Signed out after ${duration(r.created_at, r.logout_at)}` : "Open or expired"}</span> },
].filter(Boolean);

function LoginsTab() {
  const t = useServerTable(loginHistory, { initialFilters: { q: "", success: "", portal: "", days: "7" }, initialSort: "-created_at", refreshMs: 15000 });
  const f = t.filters;
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <SearchBox value={f.q} onChange={(v) => t.setFilter("q", v)} placeholder="Name, email or IP address" />
        <Segmented label="Result" value={f.success} onChange={(v) => t.setFilter("success", v)} options={[["", "All"], ["true", "Successful"], ["false", "Failed"]]} />
        <Segmented label="Page" value={f.portal} onChange={(v) => t.setFilter("portal", v)} options={[["", "Both pages"], ["admin", "Admin"], ["employee", "Employee"]]} />
        <Segmented label="Period" value={f.days} onChange={(v) => t.setFilter("days", v)} options={PERIODS} />
        <button className="btn-ghost" onClick={() => downloadCsv("sign_in_history.csv", t.rows, [["created_at", "Time (UTC)"], ["user_name", "Name"], ["email", "Email"], ["portal", "Page"],
          [(r) => (r.success ? "success" : r.reason), "Result"], ["ip_address", "IP"], [(r) => device(r.user_agent), "Device"], ["logout_at", "Signed out (UTC)"]])}>
          <Download size={16} /> Export view
        </button>
      </div>
      <DataTable columns={loginColumns(true)} rows={t.rows} total={t.total} page={t.page} pageSize={t.pageSize} onPage={t.setPage}
        onPageSize={t.setPageSize} sort={t.sort} onSort={t.setSort} loading={t.loading} empty="No sign-ins match these filters." />
    </div>
  );
}

function ActivityTab() {
  const { openDocument } = useUI();
  const t = useServerTable(activityLog, { initialFilters: { q: "", category: "", days: "7" }, initialSort: "-timestamp", pageSize: 50, refreshMs: 15000 });
  const f = t.filters;
  const columns = [
    { key: "when", header: "When", sortKey: "timestamp", render: (a) => <span className="text-muted">{fmtDateTime(a.timestamp)}</span> },
    { key: "who", header: "Who", render: (a) => <span className="font-medium">{a.user_name}</span> },
    { key: "what", header: "Action", sortKey: "action", render: (a) => <span className={/failed|denied|error|throttled|purge/.test(a.action) ? "font-medium text-reject" : ""}>{actionLabel(a.action)}</span> },
    { key: "item", header: "Item", render: (a) => a.entity_type === "document" && a.entity_id
      ? <button className="link" onClick={() => openDocument(a.entity_id)}>Document #{a.entity_id}</button>
      : a.entity_id ? `${a.entity_type} #${a.entity_id}` : "-" },
    { key: "details", header: "Details", nowrap: false, className: "max-w-[320px] text-muted", render: (a) => <span className="line-clamp-2" title={a.details || ""}>{a.details || "-"}</span> },
    { key: "ip", header: "IP address", render: (a) => <span className="font-mono text-[13px] text-muted">{a.ip_address || "-"}</span> },
  ];
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <SearchBox value={f.q} onChange={(v) => t.setFilter("q", v)} placeholder="Person, action, file or IP" />
        <select className="field !w-auto" value={f.category} onChange={(e) => t.setFilter("category", e.target.value)} aria-label="Type of activity">
          {CATEGORIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <Segmented label="Period" value={f.days} onChange={(v) => t.setFilter("days", v)} options={PERIODS} />
        <button className="btn-ghost" onClick={() => downloadCsv("activity_log.csv", t.rows, [["timestamp", "Time (UTC)"], ["user_name", "Who"], ["action", "Action"],
          ["entity_type", "Item type"], ["entity_id", "Item id"], ["details", "Details"], ["ip_address", "IP"], ["request_id", "Request id"]])}>
          <Download size={16} /> Export view
        </button>
      </div>
      <DataTable columns={columns} rows={t.rows} total={t.total} page={t.page} pageSize={t.pageSize} onPage={t.setPage}
        onPageSize={t.setPageSize} sort={t.sort} onSort={t.setSort} loading={t.loading} empty="Nothing recorded for these filters." />
    </div>
  );
}

/** Administrators: every sign-in attempt and every recorded action, from login_history and audit_logs. */
export default function Activity() {
  const [tab, setTab] = useState("logins");
  const { data: s } = usePolling(loginStats, 15000);
  return (
    <div className="grid gap-5">
      <StatStrip>
        <StatCard label="Sign-ins, last 24 h" value={s?.logins_24h} accent="var(--color-approve)" />
        <StatCard label="Failed attempts, 24 h" value={s?.failed_24h} accent="var(--color-reject)" />
        <StatCard label="People signed in, 24 h" value={s?.unique_users_24h} />
        <StatCard label="Active sessions" value={s?.active_sessions} />
        <StatCard label="Locked accounts" value={s?.locked_accounts?.length} accent="var(--color-escalate)" />
        <div className="rounded-xl border border-rule bg-sheet px-5 py-4 text-[13px] text-muted shadow-sheet">
          {s?.locked_accounts?.length ? <>Locked now:<br /><span className="break-all text-fg">{s.locked_accounts.join(", ")}</span></> : "No account is locked."}
        </div>
      </StatStrip>
      <Segmented label="View" value={tab} onChange={setTab} options={[["logins", "Sign-in history"], ["activity", "Activity log"]]} />
      {tab === "logins" ? <LoginsTab /> : <ActivityTab />}
    </div>
  );
}
