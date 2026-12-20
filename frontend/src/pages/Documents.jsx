import { RotateCcw, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import DataTable, { Segmented } from "../components/DataTable";
import { ConfirmDialog } from "../components/Dialog";
import ExportMenu from "../components/ExportMenu";
import { RiskBar } from "../components/DocumentTable";
import StatusBadge from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import useServerTable from "../hooks/useServerTable";
import { errorMessage } from "../services/api";
import { listUsers } from "../services/authService";
import { bulkDelete, exportParams, purgeDocument, restoreDocument, searchDocuments } from "../services/documentService";
import { STATUS, TYPES, fmtDateTime, pct, typeLabel } from "../utils/format";

const TYPE_KEYS = ["invoice", "contract", "email", "leave", "report"];

export default function Documents() {
  const { isAdmin } = useAuth();
  const { openDocument, toast } = useUI();
  // links in notification e-mails end with ?open=<id>
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const id = Number(params.get("open"));
    if (id) { openDocument(id); setParams({}, { replace: true }); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [view, setView] = useState("active");
  const [selected, setSelected] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [owners, setOwners] = useState([]);
  const t = useServerTable(searchDocuments, { initialFilters: { type: "", status: "", q: "", date_from: "", date_to: "", owner_id: "", deleted: false },
    initialSort: "-created_at", refreshMs: 8000 });

  useEffect(() => { if (isAdmin) listUsers({ page_size: 200 }).then((r) => setOwners(r.items)).catch(() => {}); }, [isAdmin]);
  useEffect(() => { t.setFilter("deleted", view === "trash"); setSelected([]); }, [view]);   // eslint-disable-line react-hooks/exhaustive-deps

  const trash = view === "trash";
  const columns = [
    { key: "reference", header: "Reference", sortKey: "reference", render: (d) => <span className="font-semibold">{d.reference || `#${d.id}`}</span> },
    { key: "type", header: "Type", sortKey: "document_type", render: (d) => <>{typeLabel(d.document_type)}{d.sub_type && <span className="block text-xs text-muted">{d.sub_type}</span>}</> },
    { key: "filename", header: "File", sortKey: "filename", className: "max-w-[180px] truncate text-muted", render: (d) => <span title={d.filename}>{d.filename}</span> },
    isAdmin && { key: "owner", header: "Uploaded by", render: (d) => d.owner_name },
    { key: "confidence", header: "Confidence", sortKey: "confidence", render: (d) => <span className="tabular-nums">{pct(d.confidence)}</span> },
    { key: "risk", header: "Risk", sortKey: "risk_score", render: (d) => <RiskBar value={d.risk_score} /> },
    { key: "status", header: "Status", sortKey: "status", render: (d) => <StatusBadge status={d.status} /> },
    { key: "created", header: trash ? "Deleted" : "Received", sortKey: "created_at", render: (d) => <span className="text-muted">{fmtDateTime(trash ? d.deleted_at : d.created_at)}</span> },
    trash && { key: "actions", header: "", render: (d) => (
      <span className="flex justify-end gap-3" onClick={(e) => e.stopPropagation()}>
        <button className="link inline-flex items-center gap-1 text-sm" onClick={() => act(() => restoreDocument(d.id), `${d.reference || d.filename} restored`)}><RotateCcw size={14} />Restore</button>
        <button className="inline-flex items-center gap-1 text-sm text-reject underline underline-offset-4" onClick={() => setConfirm({ kind: "purge", doc: d })}>Delete permanently</button>
      </span>
    ) },
  ].filter(Boolean);

  async function act(fn, ok) {
    try { await fn(); toast(ok); t.reload(); } catch (e) { toast(errorMessage(e)); }
  }

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        {isAdmin && <Segmented label="View" value={view} onChange={setView} options={[["active", "Documents"], ["trash", "Trash"]]} />}
        <label className="flex min-w-60 flex-1 items-center gap-2 rounded-lg border border-rule bg-sheet px-3 transition-[border-color,box-shadow] focus-within:border-accent focus-within:shadow-[0_0_0_4px_rgb(37_87_214/.12)]">
          <Search size={17} className="text-muted" />
          <input value={t.filters.q} onChange={(e) => t.setFilter("q", e.target.value)} placeholder="Reference, file name or sub-type" className="w-full bg-transparent py-2.5 outline-none" aria-label="Search documents" />
        </label>
        <ExportMenu params={exportParams({ ...t.filters, deleted: undefined })} toast={toast} />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <select className="field !w-auto" value={t.filters.type} onChange={(e) => t.setFilter("type", e.target.value)} aria-label="Type">
          <option value="">All types</option>{TYPE_KEYS.map((k) => <option key={k} value={k}>{TYPES[k]}</option>)}
        </select>
        <select className="field !w-auto" value={t.filters.status} onChange={(e) => t.setFilter("status", e.target.value)} aria-label="Status">
          <option value="">Any status</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
        {isAdmin && (
          <select className="field !w-auto" value={t.filters.owner_id} onChange={(e) => t.setFilter("owner_id", e.target.value)} aria-label="Uploaded by">
            <option value="">Anyone</option>{owners.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
        )}
        <label className="flex items-center gap-2 text-sm text-muted">From <input type="date" className="field !w-auto !py-2" value={t.filters.date_from} onChange={(e) => t.setFilter("date_from", e.target.value)} /></label>
        <label className="flex items-center gap-2 text-sm text-muted">To <input type="date" className="field !w-auto !py-2" value={t.filters.date_to} onChange={(e) => t.setFilter("date_to", e.target.value)} /></label>
        {(t.filters.type || t.filters.status || t.filters.q || t.filters.date_from || t.filters.date_to || t.filters.owner_id) &&
          <button className="link text-sm" onClick={() => { t.resetFilters(); t.setFilter("deleted", trash); }}>Clear filters</button>}
      </div>

      {isAdmin && !trash && selected.length > 0 && (
        <div className="pop-in flex items-center justify-between rounded-lg bg-ink px-4 py-2.5 text-sm text-white">
          <span>{selected.length} selected</span>
          <span className="flex gap-3">
            <button className="underline underline-offset-4" onClick={() => setSelected([])}>Clear selection</button>
            <button className="inline-flex items-center gap-1.5 rounded-md bg-reject px-3 py-1.5 font-semibold" onClick={() => setConfirm({ kind: "bulk" })}><Trash2 size={15} />Move to trash</button>
          </span>
        </div>
      )}

      <DataTable columns={columns} rows={t.rows} total={t.total} page={t.page} pageSize={t.pageSize} onPage={t.setPage} onPageSize={t.setPageSize}
        sort={t.sort} onSort={t.setSort} loading={t.loading} onRowClick={(d) => openDocument(d.id)}
        selectable={isAdmin && !trash} selected={selected} onSelect={setSelected}
        empty={trash ? "The trash is empty." : t.filters.q || t.filters.type || t.filters.status ? "No documents match these filters." : "No documents yet. Upload one from your desk."} />

      <ConfirmDialog open={confirm?.kind === "bulk"} title="Move documents to the trash?" danger confirmText="Move to trash"
        message={<p>{selected.length} document{selected.length > 1 ? "s" : ""} will be hidden from everyone. You can restore them from the trash.</p>}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          try { const r = await bulkDelete(selected); toast(`${r.deleted.length} moved to the trash${r.skipped.length ? `, ${r.skipped.length} skipped (still processing)` : ""}`); setSelected([]); t.reload(); }
          catch (e) { toast(errorMessage(e)); }
        }} />
      <ConfirmDialog open={confirm?.kind === "purge"} title="Delete permanently?" danger confirmText="Delete permanently" typeToConfirm="delete"
        message={<p>{confirm?.doc?.reference || confirm?.doc?.filename}, its workflow history and the stored file will be removed for good. This can't be undone.</p>}
        onClose={() => setConfirm(null)} onConfirm={() => act(() => purgeDocument(confirm.doc.id), "Deleted permanently")} />
    </div>
  );
}
