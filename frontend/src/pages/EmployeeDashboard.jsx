import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { Skeleton } from "../components/motion";
import ProgressTrail from "../components/ProgressTrail";
import StatCard, { StatStrip } from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import UploadZone from "../components/UploadZone";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import { getMeta, getQueue, getSummary, searchDocuments } from "../services/documentService";
import { STATUS, isWorking, timeAgo, typeLabel } from "../utils/format";

function DocCard({ d, onOpen }) {
  const reason = (d.decision_reasons || [])[0];
  return (
    <motion.li layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.97 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}>
      <motion.button onClick={() => onOpen(d.id)} whileHover={{ y: -2 }}
        className="sheet relative grid h-full w-full gap-3.5 p-4 text-left transition-shadow hover:shadow-float">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <b className="block truncate text-[15.5px] font-semibold">{d.reference || d.filename}</b>
            <span className="text-[13px] text-muted">{d.document_type ? typeLabel(d.document_type) : "Identifying type"}{d.sub_type ? `, ${d.sub_type}` : ""}, {timeAgo(d.created_at)}</span>
          </div>
          <StatusBadge status={d.status} />
        </div>
        <ProgressTrail doc={d} />
        <div className="min-h-10 border-t border-rule/70 pt-3 text-[13.5px]">
          {isWorking(d.status) ? <span className="text-muted">Processing…</span> : (
            <>
              <span className="mb-0.5 block text-[12px] font-semibold" style={{ color: STATUS[d.status]?.color }}>
                {d.status === "ESCALATED" ? "Sent for approval" : "Recommendation"}
              </span>
              <span className="line-clamp-2">{reason || "No issues found."}{d.routed_to && d.routed_to !== "Filed" ? ` Routed to ${d.routed_to}.` : ""}</span>
            </>
          )}
        </div>
      </motion.button>
    </motion.li>
  );
}

export default function EmployeeDashboard() {
  const { openDocument } = useUI();
  const { isReviewer } = useAuth();
  const { data: queue } = usePolling(() => (isReviewer ? getQueue() : Promise.resolve(null)), 8000);
  const { data: meta } = usePolling(getMeta, 60000);
  const { data: docs, refresh } = usePolling(() => searchDocuments({ page_size: 9, sort: "-created_at" }).then((r) => r.items),
    (d) => (d?.some((x) => isWorking(x.status)) ? 500 : 5000));
  const working = docs?.some((x) => isWorking(x.status));
  const { data: s, refresh: refreshSummary } = usePolling(getSummary, () => (working ? 1500 : 6000));
  const st = s?.status;

  return (
    <div className="grid gap-5">
      <UploadZone onUploaded={() => { refresh(); refreshSummary(); }} maxMb={meta?.max_upload_mb} />

      <StatStrip>
        <StatCard i={0} label="Submitted" value={s?.total} />
        <StatCard i={1} label="In progress" value={st ? (st.PENDING || 0) + (st.UNDER_REVIEW || 0) : undefined} accent="var(--color-accent)" />
        <StatCard i={2} label="Awaiting approval" value={st?.ESCALATED} accent="var(--color-escalate)" />
        <StatCard i={3} label="Approved" value={st?.APPROVED} accent="var(--color-approve)" />
        <StatCard i={4} label="Rejected" value={st?.REJECTED} accent="var(--color-reject)" />
        <StatCard i={5} label="Avg. processing" value={s?.avg_processing_seconds} suffix=" s" decimals={1} />
      </StatStrip>

      {isReviewer && queue && (
        <section className="sheet flex flex-wrap items-center justify-between gap-3 p-4">
          <p className="text-[15px]">{queue.length
            ? <><b className="font-semibold">{queue.length} document{queue.length > 1 ? "s" : ""}</b> from your department {queue.length > 1 ? "are" : "is"} waiting for your approval.</>
            : "Nothing is waiting for your approval."}</p>
          {queue.length > 0 && <Link to="/workflow" className="btn-primary">Open approvals <ArrowRight size={15} /></Link>}
        </section>
      )}

      <section>
        <header className="mb-3 flex items-baseline justify-between">
          <h2 className="text-[17px] font-semibold">Recent documents</h2>
          <Link to="/documents" className="inline-flex items-center gap-1 text-[13.5px] font-medium text-accent hover:underline">All documents <ArrowRight size={14} /></Link>
        </header>
        {!docs ? (
          <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="sheet grid gap-3 p-4"><Skeleton className="h-5 w-1/2" /><Skeleton className="h-3 w-3/4" /><Skeleton className="h-1.5 w-full" /><Skeleton className="h-8 w-full" /></div>)}</div>
        ) : !docs.length ? (
          <p className="sheet p-10 text-center text-muted">No documents yet. Upload one above to start.</p>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
            <AnimatePresence initial={false}>{docs.map((d) => <DocCard key={d.id} d={d} onOpen={openDocument} />)}</AnimatePresence>
          </ul>
        )}
      </section>
    </div>
  );
}
