import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import ExportMenu from "../components/ExportMenu";
import { getSummary } from "../services/documentService";
import { STATUS, fmtDateTime, typeLabel } from "../utils/format";
import { DayChart, StatusDonut } from "../components/Charts";
import { Reveal, Skeleton } from "../components/motion";

const STACK = ["APPROVED", "ESCALATED", "REJECTED", "UNDER_REVIEW"];

function Card({ title, hint, children, className = "" }) {
  return (
    <Reveal className={`sheet p-5 ${className}`}>
      <header className="mb-4 flex items-baseline justify-between gap-3"><h2 className="text-[16px] font-semibold">{title}</h2>{hint && <span className="text-[13px] text-muted">{hint}</span>}</header>
      {children}
    </Reveal>
  );
}

function Confusion({ model }) {
  if (!model?.confusion_matrix) return <p className="text-sm text-muted">Evaluation results are not available for the current model.</p>;
  const { classes, confusion_matrix: cm } = model;
  return (
    <div className="overflow-x-auto">
      <table className="text-[13px]">
        <thead><tr><th />{classes.map((c) => <th key={c} className="px-2.5 py-1.5 font-medium text-muted">{typeLabel(c)}</th>)}</tr></thead>
        <tbody>
          {cm.map((row, i) => (
            <tr key={i}>
              <th className="px-2.5 py-1.5 text-right font-medium text-muted">{typeLabel(classes[i])}</th>
              {row.map((v, j) => (
                <td key={j} className="px-3 py-1.5 text-center tabular-nums"
                  style={{ background: i === j ? `rgba(21,122,75,${Math.min(0.85, (v / Math.max(1, ...row)) * 0.6 + 0.08)})` : v ? "#FBE5E9" : "transparent" }}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">Rows: actual type. Columns: predicted type. Evaluated on {model.test_size} held-out documents.</p>
    </div>
  );
}

export default function Reports() {
  const { isAdmin } = useAuth();
  const { toast } = useUI();
  const { data: s } = usePolling(getSummary, 8000);
  const m = s?.model;
  const bands = s ? [
    { band: "High (≥ 0.75)", count: s.confidence_bands.high, fill: "var(--color-approve)" },
    { band: "Medium", count: s.confidence_bands.medium, fill: "var(--color-escalate)" },
    { band: "Low (< 0.45)", count: s.confidence_bands.low, fill: "var(--color-reject)" },
  ] : [];

  return (
    <div className="grid gap-5">
      <div className="flex justify-end">
        <ExportMenu toast={toast} />
      </div>
      <div className="grid gap-5 xl:grid-cols-3">
        <Card title="Documents per day" hint="Last 14 days" className="xl:col-span-2">{s ? <DayChart data={s.per_day} /> : <Skeleton className="h-[250px] w-full" />}</Card>
        <Card title="Decisions">{s ? <StatusDonut status={s.status} /> : <Skeleton className="h-[150px] w-full" />}
          <dl className="mt-5 grid grid-cols-2 gap-3 border-t border-rule pt-4 text-sm">
            <div><dt className="text-muted">Automated</dt><dd className="text-xl font-semibold tabular-nums">{s?.auto_decided ?? 0}</dd></div>
            <div><dt className="text-muted">Reviewer decisions</dt><dd className="text-xl font-semibold tabular-nums">{s?.human_decided ?? 0}</dd></div>
          </dl>
        </Card>
        <Card title="Outcomes by document type" className="xl:col-span-2">
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={(s?.by_type || []).map((t) => ({ ...t, name: typeLabel(t.type) }))} layout="vertical" margin={{ left: 10, right: 10 }}>
              <CartesianGrid horizontal={false} stroke="#EEF1F5" />
              <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12, fill: "#5A6782" }} axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="name" width={90} tick={{ fontSize: 13, fill: "#0F1A2E" }} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: "rgba(37,87,214,.06)" }} />
              <Legend iconType="square" wrapperStyle={{ fontSize: 13 }} />
              {STACK.map((k) => <Bar key={k} dataKey={k} name={STATUS[k].label} stackId="a" fill={STATUS[k].color} />)}
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Classification confidence">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={bands} margin={{ left: -20 }}>
              <XAxis dataKey="band" tick={{ fontSize: 12, fill: "#5A6782" }} axisLine={false} tickLine={false} />
              <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#5A6782" }} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: "rgba(37,87,214,.06)" }} />
              <Bar dataKey="count" name="Documents" radius={[4, 4, 0, 0]} isAnimationActive>
                {bands.map((b) => <Cell key={b.band} fill={b.fill} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <p className="text-xs text-muted">Medium and low confidence documents are always reviewed by a person.</p>
        </Card>

        {isAdmin && m && (
          <>
            <Card title="Classification model" hint={m.trained_at ? `Last trained ${fmtDateTime(m.trained_at)}` : undefined} className="xl:col-span-2">
              <div className="mb-4 grid grid-cols-3 gap-4">
                <div><div className="text-sm text-muted">Accuracy</div><div className="text-2xl font-semibold tabular-nums">{m.accuracy != null ? `${(m.accuracy * 100).toFixed(1)}%` : "-"}</div></div>
                <div><div className="text-sm text-muted">Macro F1</div><div className="text-2xl font-semibold tabular-nums">{m.macro_f1 != null ? `${(m.macro_f1 * 100).toFixed(1)}%` : "-"}</div></div>
                <div><div className="text-sm text-muted">Train / test</div><div className="text-2xl font-semibold tabular-nums">{m.train_size ?? "-"} / {m.test_size ?? "-"}</div></div>
              </div>
              {m.per_class && (
                <table className="mb-4 w-full text-sm">
                  <thead><tr className="text-left text-muted">{["Type", "Precision", "Recall", "F1", "Test docs"].map((h) => <th key={h} className="py-1.5 font-medium">{h}</th>)}</tr></thead>
                  <tbody>{Object.entries(m.per_class).map(([c, v]) => (
                    <tr key={c} className="border-t border-[#EEF1F5] tabular-nums"><td className="py-1.5">{typeLabel(c)}</td><td>{v.precision.toFixed(3)}</td><td>{v.recall.toFixed(3)}</td><td>{v["f1-score"].toFixed(3)}</td><td>{v.support}</td></tr>
                  ))}</tbody>
                </table>
              )}
              <Confusion model={m} />
            </Card>
            <Card title="Agent performance">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-muted"><th className="py-1.5 font-medium">Agent</th><th className="font-medium">Runs</th><th className="font-medium">Avg</th><th className="font-medium">Failed</th></tr></thead>
                <tbody>{(s.agents || []).map((a) => (
                  <tr key={a.agent} className="border-t border-[#EEF1F5] tabular-nums"><td className="py-2">{a.agent.replace(" Agent", "")}</td><td>{a.runs}</td><td>{a.avg_ms} ms</td><td className={a.failures ? "text-reject" : ""}>{a.failures}</td></tr>
                ))}</tbody>
              </table>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
