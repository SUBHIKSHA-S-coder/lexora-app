import { motion } from "framer-motion";
import { Play, Upload } from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import AgentNetwork from "../components/AgentNetwork";
import { DayChart, StackedRows, StatusDonut } from "../components/Charts";
import { RiskBar } from "../components/DocumentTable";
import { Reveal, Skeleton } from "../components/motion";
import StatCard, { StatStrip } from "../components/StatCard";
import UploadZone from "../components/UploadZone";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import { errorMessage } from "../services/api";
import { getAgentActivity, getLive, getMeta, getQueue, getSummary, processSampleFiles } from "../services/documentService";
import { fmtTime, isWorking, typeLabel } from "../utils/format";

export function Panel({ title, action, children, className = "", delay = 0 }) {
  return (
    <Reveal delay={delay} className={`sheet p-5 ${className}`}>
      <header className="mb-4 flex items-baseline justify-between gap-3">
        <h2 className="text-[16px] font-semibold">{title}</h2>
        {action}
      </header>
      {children}
    </Reveal>
  );
}

const loadingRows = (n = 4) => <div className="grid gap-3">{[...Array(n)].map((_, i) => <Skeleton key={i} className="h-5 w-full" />)}</div>;

export default function AdminDashboard() {
  const { openDocument, toast } = useUI();
  const upload = useRef(null);
  const { data: meta } = usePolling(getMeta, 60000);
  const { data: live, refresh: refreshLive } = usePolling(getLive, (d) => (d?.some((x) => isWorking(x.status)) ? 500 : 3500));
  const { data: s } = usePolling(getSummary, 5000);
  const { data: queue } = usePolling(getQueue, 5000);
  const { data: activity } = usePolling(() => getAgentActivity(14), 4000);
  const st = s?.status;

  async function samples() {
    try {
      const r = await processSampleFiles(8);
      toast(`Processing ${r.queued} sample files`);
      setTimeout(refreshLive, 500);
    } catch (e) { toast(errorMessage(e)); }
  }

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-end gap-2">
        {meta?.sample_files_available && <button className="btn-ghost" onClick={samples}><Play size={15} /> Process sample files</button>}
        <button className="btn-primary" onClick={() => upload.current?.open()}><Upload size={16} /> Upload documents</button>
      </div>
      <UploadZone ref={upload} compact onUploaded={() => refreshLive()} maxMb={meta?.max_upload_mb} />

      {s?.model?.mode === "Keyword fallback" && (
        <p role="alert" className="rounded-lg border border-escalate/40 bg-escalate/10 px-4 py-3 text-sm">
          <b className="font-semibold">The trained classifier is not loaded.</b> Documents are typed by keywords and every one
          goes to a person until the model files are restored or a version is activated under Administration → Model.
        </p>
      )}

      <StatStrip>
        <StatCard i={0} label="Total documents" value={s?.total} />
        <StatCard i={1} label="Not started" value={st?.PENDING} accent="var(--color-pending)" />
        <StatCard i={2} label="Processing" value={st?.UNDER_REVIEW} accent="var(--color-accent)" />
        <StatCard i={3} label="Escalated" value={st?.ESCALATED} accent="var(--color-escalate)" />
        <StatCard i={4} label="Approved" value={st?.APPROVED} accent="var(--color-approve)" />
        <StatCard i={5} label="Rejected" value={st?.REJECTED} accent="var(--color-reject)" />
      </StatStrip>

      <AgentNetwork docs={live} agents={s?.agents} chatbot={s?.chatbot} />

      <div className="grid gap-5 xl:grid-cols-3">
        <Panel title="Documents per day" action={<span className="text-[13px] text-muted">Last 14 days</span>} className="xl:col-span-2">
          {s ? <DayChart data={s.per_day} /> : <Skeleton className="h-[250px] w-full" />}
        </Panel>
        <Panel title="Decisions" delay={0.05}>
          {s ? <StatusDonut status={st} /> : <Skeleton className="h-[150px] w-full" />}
          {s?.overdue_reviews > 0 && (
            <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-5 rounded-lg border border-reject/20 bg-[#FDF1F3] px-3 py-2 text-[13.5px] text-reject">
              {s.overdue_reviews} review{s.overdue_reviews > 1 ? "s are" : " is"} past the deadline.
            </motion.p>
          )}
        </Panel>

        <Panel title="Approval queue" action={<Link to="/workflow" className="text-[13.5px] font-medium text-accent hover:underline">Open approvals</Link>} className="xl:col-span-2">
          {s?.queues && (
            <dl className="mb-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]" aria-label="Waiting, by who must decide">
              {[["manager", "Managers"], ["admin", "Administrators"], ["senior_admin", "Senior administrators"]].map(([k, label]) => (
                <div key={k} className="flex items-baseline gap-1.5"><dt className="text-muted">{label}</dt><dd className="font-semibold tabular-nums">{s.queues[k]}</dd></div>
              ))}
            </dl>
          )}
          {!queue ? loadingRows() : !queue.length ? <p className="py-6 text-center text-muted">No documents are waiting for approval.</p> : (
            <ul className="divide-y divide-rule/70">
              {queue.slice(0, 6).map((d, i) => (
                <motion.li key={d.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.04 }}>
                  <button onClick={() => openDocument(d.id)} className="grid w-full grid-cols-[1fr_auto] items-center gap-3 rounded-md px-2 py-2.5 text-left transition-colors hover:bg-subtle sm:grid-cols-[170px_1fr_auto]">
                    <span className="font-semibold">{d.reference || d.filename}</span>
                    <span className="truncate text-[13.5px] text-muted max-sm:hidden">{(d.decision_reasons || [])[0]}</span>
                    <RiskBar value={d.risk_score} />
                  </button>
                </motion.li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Processing activity" delay={0.05}>
          <ol className="grid max-h-[300px] gap-2.5 overflow-y-auto pr-1 text-[13.5px]">
            {!activity && loadingRows(6)}
            {(activity || []).map((a) => (
              <motion.li key={a.id} layout initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} className="grid grid-cols-[52px_1fr] gap-2">
                <time className="whitespace-nowrap tabular-nums text-muted">{fmtTime(a.timestamp)}</time>
                <span><b className={a.success ? "font-semibold" : "font-semibold text-reject"}>{a.agent.replace(" Agent", "")}</b>{" "}
                  <button className="font-medium text-accent hover:underline" onClick={() => openDocument(a.document_id)}>{a.document}</button>
                  <span className="block text-muted">{a.action}</span>
                </span>
              </motion.li>
            ))}
            {activity && !activity.length && <li className="py-6 text-center text-muted">No processing activity yet.</li>}
          </ol>
        </Panel>

        <Panel title="Processing performance" className="xl:col-span-3"
          action={<span className="text-[13px] text-muted">{s?.measured_runs != null ? `Measured on ${s.measured_runs} finished run${s.measured_runs === 1 ? "" : "s"}` : ""}</span>}>
          {!s ? loadingRows(3) : (
            <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
              <dl className="grid grid-cols-2 content-start gap-4 text-sm">
                <div><dt className="text-muted">Average per document</dt><dd className="text-[22px] font-semibold tabular-nums">{s.avg_processing_seconds} s</dd></div>
                <div><dt className="text-muted">Slowest 5% take over</dt><dd className="text-[22px] font-semibold tabular-nums">{s.p95_processing_seconds ?? "-"} s</dd></div>
                <div><dt className="text-muted">Decided automatically</dt><dd className="text-[22px] font-semibold tabular-nums">{s.automation_rate}%</dd></div>
                <div><dt className="text-muted">Decided by a person</dt><dd className="text-[22px] font-semibold tabular-nums">{s.human_decided}</dd></div>
              </dl>
              <table className="w-full text-sm">
                <thead><tr className="text-left text-muted"><th className="pb-2 font-medium">Stage</th><th className="pb-2 text-right font-medium">Runs</th><th className="pb-2 text-right font-medium">Average</th><th className="pb-2 text-right font-medium">Slowest 5%</th><th className="pb-2 text-right font-medium">Failures</th></tr></thead>
                <tbody className="divide-y divide-rule/70">
                  {(s.agents || []).map((a) => {
                    const top = Math.max(1, ...(s.agents || []).map((x) => x.p95_ms || 0));
                    return (
                      <tr key={a.agent}>
                        <td className="py-2">{a.agent.replace(" Agent", "")}
                          <span className="mt-1 block h-1 rounded-full bg-accent/70" style={{ width: `${Math.max(2, ((a.p95_ms || 0) / top) * 100)}%` }} aria-hidden /></td>
                        <td className="py-2 text-right tabular-nums">{a.runs}</td>
                        <td className="py-2 text-right tabular-nums">{a.avg_ms} ms</td>
                        <td className="py-2 text-right tabular-nums">{a.p95_ms ?? "-"} ms</td>
                        <td className={`py-2 text-right tabular-nums ${a.failures ? "text-reject" : ""}`}>{a.failures}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Documents by department" className="xl:col-span-2">
          {!s ? loadingRows() : s.by_department?.length ? <StackedRows rows={s.by_department} labelKey="department" />
            : <p className="py-6 text-center text-muted">No documents yet.</p>}
        </Panel>
        <Panel title="Documents by type" delay={0.05}>
          {!s ? loadingRows() : s.by_type?.length ? <StackedRows rows={s.by_type} labelKey="type" label={(r) => typeLabel(r.type)} />
            : <p className="py-6 text-center text-muted">No documents yet.</p>}
        </Panel>
      </div>
    </div>
  );
}
