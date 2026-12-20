import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { STATUS, fmtDate } from "../utils/format";

const ORDER = ["APPROVED", "ESCALATED", "REJECTED", "UNDER_REVIEW"];
const COLOR = { APPROVED: "#157A4B", ESCALATED: "#D99A2B", REJECTED: "#C02B3F", UNDER_REVIEW: "#2557D6" };
const tooltip = { contentStyle: { borderRadius: 10, border: "1px solid #E1E6EE", boxShadow: "0 12px 30px -14px rgba(14,34,68,.35)", fontSize: 13 } };

export function DayChart({ data, height = 250 }) {
  const rows = (data || []).map((d) => ({ ...d, day: fmtDate(d.date + "T12:00:00Z") }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={rows} margin={{ left: -18, right: 4, top: 6 }} barCategoryGap="28%">
        <CartesianGrid vertical={false} stroke="#EEF1F5" />
        <XAxis dataKey="day" tick={{ fontSize: 12, fill: "#5A6782" }} tickLine={false} axisLine={false} interval="preserveStartEnd" />
        <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#5A6782" }} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ fill: "rgba(37,87,214,.06)" }} {...tooltip} />
        {ORDER.map((s, i) => (
          <Bar key={s} dataKey={s} name={STATUS[s].label} stackId="a" fill={COLOR[s]} radius={i === ORDER.length - 1 ? [4, 4, 0, 0] : 0}
            animationDuration={900} animationBegin={i * 120} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function StatusDonut({ status }) {
  const data = ["APPROVED", "ESCALATED", "REJECTED"].map((s) => ({ name: STATUS[s].label, value: status?.[s] || 0, s }));
  const total = data.reduce((a, b) => a + b.value, 0);
  return (
    <div className="grid grid-cols-[minmax(120px,150px)_1fr] items-center gap-4">
      <div className="relative h-[150px]">
        <ResponsiveContainer>
          <PieChart>
            <Pie data={total ? data : [{ value: 1 }]} dataKey="value" innerRadius={52} outerRadius={72} startAngle={90} endAngle={-270} stroke="none"
              paddingAngle={total ? 2 : 0} animationDuration={900}>
              {(total ? data : [{}]).map((d, i) => <Cell key={i} fill={total ? COLOR[d.s] : "#EEF1F6"} />)}
            </Pie>
            {total > 0 && <Tooltip {...tooltip} />}
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
          <span className="text-[26px] font-bold leading-none tabular-nums">{total.toLocaleString("en-IN")}</span>
          <span className="text-xs text-muted">decided</span>
        </div>
      </div>
      <ul className="grid gap-2 text-[14px]">
        {data.map((d) => (
          <li key={d.s} className="flex items-center gap-2 whitespace-nowrap">
            <i className="h-2.5 w-2.5 rounded-full" style={{ background: COLOR[d.s] }} />{d.name}
            <b className="ml-auto tabular-nums">{d.value}</b>
            <span className="w-11 text-right text-[12.5px] tabular-nums text-muted">{total ? Math.round((d.value / total) * 100) : 0}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Horizontal stacked bars, e.g. outcome by type or by department. */
export function StackedRows({ rows, labelKey, label = (r) => r[labelKey] }) {
  const max = Math.max(1, ...rows.map((r) => r.total));
  return (
    <div className="grid gap-3">
      {rows.map((r) => (
        <div key={r[labelKey]} className="grid grid-cols-[minmax(90px,140px)_1fr_44px] items-center gap-3 text-[13.5px]">
          <span className="truncate font-medium">{label(r)}</span>
          <span className="flex h-2.5 overflow-hidden rounded-full bg-[#EEF1F6]">
            {["APPROVED", "ESCALATED", "REJECTED", "UNDER_REVIEW", "PENDING"].map((st) => r[st] ? (
              <span key={st} title={`${STATUS[st].label}: ${r[st]}`} className="h-full origin-left animate-[grow_.9s_cubic-bezier(.22,1,.36,1)_both]"
                style={{ width: `${(r[st] / max) * 100}%`, background: COLOR[st] || "#94A3B8" }} />
            ) : null)}
          </span>
          <span className="text-right tabular-nums text-muted">{r.total}</span>
        </div>
      ))}
    </div>
  );
}
