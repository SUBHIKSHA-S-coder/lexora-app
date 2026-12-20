import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { CircleCheck, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Segmented } from "../components/DataTable";
import { RiskBar } from "../components/DocumentTable";
import { Skeleton } from "../components/motion";
import ReviewCard from "../components/ReviewCard";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import { getQueue, searchDocuments } from "../services/documentService";
import { STATUS, TYPES, fmtTime, isWorking, typeLabel } from "../utils/format";

// The board's columns are the statuses the backend actually records.
const COLUMNS = [
  ["PENDING", "Submitted"],
  ["UNDER_REVIEW", "Processing"],
  ["ESCALATED", "Awaiting approval"],
  ["APPROVED", "Approved"],
  ["REJECTED", "Rejected"],
];
const STAGE = { ingestion: "Intake", extraction: "Understanding", classification: "Classification", decision: "Decision", escalation: "Routing", notification: "Notification" };

function BoardCard({ d, onOpen }) {
  return (
    <motion.button layout layoutId={`board-${d.id}`} onClick={() => onOpen(d.id)}
      initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }}
      transition={{ layout: { type: "spring", stiffness: 260, damping: 30 }, duration: 0.2 }}
      whileHover={{ y: -2 }}
      className="w-full min-w-0 overflow-hidden rounded-lg border border-rule bg-sheet p-3 text-left shadow-sheet transition-shadow hover:shadow-float">
      <b className="block truncate text-[14px] font-semibold">{d.reference || d.filename}</b>
      <span className="block truncate text-[12.5px] text-muted">{typeLabel(d.document_type)}{d.sub_type ? `, ${d.sub_type}` : ""}</span>
      {d.owner_name && <span className="block truncate text-[12px] text-muted">{d.owner_name}</span>}
      <p className="mt-2 line-clamp-2 min-h-[34px] text-[12.5px]">
        {isWorking(d.status)
          ? <span className="inline-flex items-center gap-1.5 text-accent"><span className="pulse-dot h-1.5 w-1.5 rounded-full bg-accent" />{d.current_stage ? `${STAGE[d.current_stage] || d.current_stage} agent` : "Queued"}</span>
          : (d.decision_reasons || [])[0]}
      </p>
      <span className="mt-2 flex items-center justify-between text-[11.5px] text-muted"><RiskBar value={d.risk_score} /><span className="truncate pl-2">{fmtTime(d.updated_at)}</span></span>
    </motion.button>
  );
}

function Board({ docs }) {
  const { openDocument } = useUI();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const shown = useMemo(() => (docs || []).filter((d) =>
    (!type || d.document_type === type) && (!q || `${d.reference} ${d.filename} ${d.owner_name}`.toLowerCase().includes(q.toLowerCase()))), [docs, q, type]);

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <label className="relative">
          <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input className="field !w-72 !pl-9" placeholder="Search reference, file or owner" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search the board" />
        </label>
        <select className="field !w-auto" value={type} onChange={(e) => setType(e.target.value)} aria-label="Document type">
          <option value="">All types</option>
          {["invoice", "contract", "email", "leave", "report"].map((t) => <option key={t} value={t}>{TYPES[t]}</option>)}
        </select>
      </div>
      {!docs ? (
        <div className="grid grid-cols-5 gap-3">{COLUMNS.map(([k]) => <Skeleton key={k} className="h-[50vh] w-full" />)}</div>
      ) : (
        <LayoutGroup>
          <div className="grid grid-cols-[repeat(5,minmax(220px,1fr))] gap-3 overflow-x-auto pb-3">
            {COLUMNS.map(([status, title]) => {
              const list = shown.filter((d) => d.status === status);
              return (
                <section key={status} className="flex min-h-[60vh] min-w-0 flex-col rounded-xl border border-rule bg-[#EEF1F6] p-2.5" aria-label={title}>
                  <header className="mb-2.5 flex items-center justify-between px-1">
                    <h3 className="flex items-center gap-2 text-[13.5px] font-semibold"><i className="h-2 w-2 rounded-full" style={{ background: STATUS[status].color }} />{title}</h3>
                    <motion.span key={list.length} initial={{ scale: 1.3 }} animate={{ scale: 1 }} className="rounded-full bg-sheet px-2 text-[12px] font-semibold tabular-nums text-muted">{list.length}</motion.span>
                  </header>
                  <div className="grid content-start gap-2">
                    <AnimatePresence initial={false}>
                      {list.slice(0, 40).map((d) => <BoardCard key={d.id} d={d} onOpen={openDocument} />)}
                    </AnimatePresence>
                    {!list.length && <p className="px-1 py-3 text-center text-[12.5px] text-muted">No documents</p>}
                    {list.length > 40 && <p className="px-1 text-center text-[12px] text-muted">+{list.length - 40} more in Documents</p>}
                  </div>
                </section>
              );
            })}
          </div>
        </LayoutGroup>
      )}
    </div>
  );
}

export default function Workflow() {
  const { isReviewer } = useAuth();
  const [tab, setTab] = useState(isReviewer ? "review" : "board");
  const { data: docs } = usePolling(() => searchDocuments({ page_size: 200, sort: "-updated_at" }).then((r) => r.items), (d) => (d?.some((x) => isWorking(x.status)) ? 500 : 4000));
  const { data: queue, refresh, setData } = usePolling(() => (isReviewer ? getQueue() : Promise.resolve([])), 6000);

  return (
    <div className="grid gap-5">
      {isReviewer && (
        <Segmented label="View" value={tab} onChange={setTab} options={[["review", `Approvals${queue?.length ? ` (${queue.length})` : ""}`], ["board", "Board"]]} />
      )}
      {tab === "board" && <Board docs={docs} />}
      {tab === "review" && (
        <div className="grid gap-3.5">
          <AnimatePresence initial={false} mode="popLayout">
            {(queue || []).map((d) => (
              <ReviewCard key={d.id} doc={d} onDone={() => { setData((q) => q.filter((x) => x.id !== d.id)); refresh(); }} />
            ))}
          </AnimatePresence>
          {queue && !queue.length && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="sheet grid justify-items-center gap-2 px-6 py-16 text-center">
              <span className="grid h-12 w-12 place-items-center rounded-full bg-[#E6F4EC] text-approve"><CircleCheck size={24} /></span>
              <p className="mt-2 text-[16px] font-semibold">No pending approvals</p>
              <p className="text-muted">Documents that need a decision at your approval level will appear here.</p>
            </motion.div>
          )}
          {!queue && <Skeleton className="h-40 w-full" />}
        </div>
      )}
    </div>
  );
}
