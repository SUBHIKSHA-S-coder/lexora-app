// Shared labels and formatters. Dates arrive from the API in UTC and are shown in local time.

export const STATUS = {
  PENDING: { label: "Submitted", stamp: null, color: "var(--color-pending)", pill: "bg-[#EEF1F5] text-pending" },
  UNDER_REVIEW: { label: "Processing", stamp: null, color: "var(--color-accent)", pill: "bg-accent-soft text-accent" },
  APPROVED: { label: "Approved", stamp: "Approved", color: "var(--color-approve)", pill: "bg-[#E6F4EC] text-approve" },
  REJECTED: { label: "Rejected", stamp: "Rejected", color: "var(--color-reject)", pill: "bg-[#FCEBEE] text-reject" },
  ESCALATED: { label: "Needs review", stamp: "Needs review", color: "var(--color-escalate)", pill: "bg-[#FFF3DC] text-[#8F5600]" },
};

// Roles, lowest to highest. Managers review their department's documents up to the manager level;
// administrators run the system; senior administrators also decide the highest-value documents.
export const ROLES = {
  employee: { label: "Employee", rank: 0 },
  manager: { label: "Manager", rank: 1 },
  admin: { label: "Administrator", rank: 2 },
  senior_admin: { label: "Senior administrator", rank: 3 },
};
export const roleLabel = (r) => ROLES[r]?.label || "Employee";
export const ADMIN_ROLES = ["admin", "senior_admin"];
/** Level an escalated document needs; older documents without one need an administrator. */
export const requiredLevel = (d) => d?.required_role || "admin";
/** Mirrors the server's check (the server decides; this only hides buttons that would be refused). */
export function canReview(user, d) {
  if (!user || user.role === "employee" || d?.status !== "ESCALATED") return false;
  if ((ROLES[user.role]?.rank ?? 0) < ROLES[requiredLevel(d)].rank) return false;
  if (user.role === "manager" && d.user_id === user.id) return false;      // nobody approves their own document
  return true;
}

export const TYPES = {
  invoice: "Invoice", contract: "Contract", email: "E-mail", leave: "Leave", report: "Report",
  unknown: "Unknown", unclassified: "Not classified",
};

export const typeLabel = (t) => TYPES[t] || (t ? t[0].toUpperCase() + t.slice(1) : "Not classified yet");
export const docLabel = (d) => d?.reference || d?.filename || "";
export const isFinal = (s) => s === "APPROVED" || s === "REJECTED" || s === "ESCALATED";
export const isWorking = (s) => s === "PENDING" || s === "UNDER_REVIEW";
export const pct = (x) => (x == null ? "-" : `${Math.round(x * 100)}%`);
export const riskColor = (r) => (r >= 60 ? "var(--color-reject)" : r >= 30 ? "var(--color-escalate)" : "var(--color-approve)");

const dt = (iso) => (iso ? new Date(iso) : null);
export const fmtTime = (iso) => dt(iso)?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) ?? "";
export const fmtDate = (iso) => dt(iso)?.toLocaleDateString([], { day: "numeric", month: "short" }) ?? "";
export const fmtDateTime = (iso) =>
  dt(iso)?.toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) ?? "";

export function timeAgo(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return fmtDate(iso);
}

export function rupees(x) {
  if (typeof x !== "number") return x;
  const whole = Number.isInteger(x);
  return "Rs. " + x.toLocaleString("en-IN", { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 });
}

const FIELD_LABELS = {
  party_a: "Party A", party_b: "Party B", num_days: "Days requested", po_number: "PO number",
  vendor_gstin: "Vendor GSTIN", invoice_no: "Invoice no.", contract_no: "Contract no.", report_no: "Report no.",
  application_no: "Application no.", employee_id: "Employee ID", term_months: "Term (months)",
  notice_days: "Notice (days)", variance_pct: "Variance %", attrition_pct: "Attrition %",
  signed_by_both: "Signed by both", email_category: "Category", message_id: "Message ID",
  annualised_value: "Value per year", grand_total: "Grand total", subtotal: "Subtotal",
};
export const fieldLabel = (k) => FIELD_LABELS[k] || k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
export function fieldValue(k, v) {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (typeof v === "number" && /total|value|amount|tax/.test(k)) return rupees(v);
  return String(v);
}

export const fileSize = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

// ── sign-in history helpers ──────────────────────────────────────────────────
export const LOGIN_REASONS = {
  wrong_password: "Wrong password", unknown_email: "No such account", locked: "Account locked",
  inactive: "Account deactivated", wrong_portal: "Wrong sign-in page",
};

/** "Chrome on Windows" from a user-agent string (good enough for an audit table). */
export function device(ua) {
  if (!ua) return "-";
  if (/swagger/i.test(ua)) return "API docs (/docs)";
  if (/python|httpx|curl|postman/i.test(ua)) return "Script / API client";
  const b = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${b} on ${os}` : b;
}

export function duration(fromIso, toIso) {
  if (!fromIso || !toIso) return "";
  const m = Math.round((new Date(toIso) - new Date(fromIso)) / 60000);
  return m < 1 ? "under a minute" : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

const ACTIONS = {
  "auth.login": "Signed in", "auth.login_failed": "Failed sign-in", "auth.logout": "Signed out",
  "auth.password_change": "Changed password", "auth.password_change_failed": "Password change refused",
  "auth.password_reset_requested": "Asked for a password reset", "auth.password_reset": "Reset password with e-mail link",
  "auth.password_reset_throttled": "Too many reset requests", "user.create": "Created a user",
  "user.password_reset_by_admin": "Admin set a new password", "user.activate": "Activated a user", "user.deactivate": "Deactivated a user",
  "document.upload": "Uploaded a document", "document.view": "Opened a document", "document.view_failed": "Tried to open a document",
  "document.download": "Downloaded the original file", "document.download_failed": "Download refused",
  "workflow.view": "Viewed a workflow", "workflow.approved": "Agents approved", "workflow.rejected": "Agents rejected",
  "workflow.escalated": "Agents escalated", "workflow.demo": "Ran the demo", "review.approved": "Approved after review",
  "review.rejected": "Rejected after review", "report.export": "Exported the CSV report", "chatbot.message": "Asked the chatbot",
  "access.denied": "Access denied", "server.error": "Server error",
  "document.delete": "Moved a document to the trash", "document.restore": "Restored a document", "document.purge": "Deleted a document permanently",
  "auth.session_revoked": "Ended a session", "user.update": "Updated a user", "workflow.sample_files": "Processed sample files",
  "settings.policy_update": "Changed the policy", "settings.department_create": "Added a department",
  "settings.department_update": "Renamed a department", "settings.department_delete": "Removed a department",
  "document.type_corrected": "Corrected a document type", "training.example.accepted": "Accepted a training example",
  "training.example.self_accepted": "Accepted own training example (two-person rule off)",
  "training.example.rejected": "Rejected a training example", "model.retrain": "Started model retraining",
  "model.activate": "Activated a model version", "model.rollback": "Rolled back the model",
};
export const actionLabel = (a) => ACTIONS[a] || a;

/** Client-side CSV download for any list of rows. */
export function downloadCsv(filename, rows, columns) {
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [columns.map(([, h]) => esc(h)).join(","), ...rows.map((r) => columns.map(([k]) => esc(typeof k === "function" ? k(r) : r[k])).join(","))].join("\n");
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: filename });
  a.click();
}
