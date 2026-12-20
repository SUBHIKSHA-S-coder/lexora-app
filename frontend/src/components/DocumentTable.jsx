import { useUI } from "../context/UIContext";
import { fmtDateTime, pct, riskColor, typeLabel } from "../utils/format";
import StatusBadge from "./StatusBadge";

export function RiskBar({ value }) {
  return (
    <span className="inline-flex items-center gap-2 tabular-nums">
      <span className="inline-block h-1.5 w-16 overflow-hidden rounded bg-[#E8EBF1]">
        <span className="block h-full rounded" style={{ width: `${value}%`, background: riskColor(value) }} />
      </span>
      {value}
    </span>
  );
}

export default function DocumentTable({ documents, showOwner = false, empty = "No documents match." }) {
  const { openDocument } = useUI();
  return (
    <div className="sheet overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="text-left text-[13px] text-muted">
            {["Reference", "Type", "File", showOwner && "Uploaded by", "Confidence", "Risk", "Status", "Received"].filter(Boolean).map((h) => (
              <th key={h} className="sticky top-0 border-b border-rule bg-sheet px-4 py-3 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {documents.length === 0 && (
            <tr><td colSpan={8} className="px-4 py-10 text-muted">{empty}</td></tr>
          )}
          {documents.map((d) => (
            <tr key={d.id} tabIndex={0} onClick={() => openDocument(d.id)} onKeyDown={(e) => e.key === "Enter" && openDocument(d.id)}
              className="cursor-pointer border-b border-[#EEF1F5] hover:bg-[#F6F8FB]">
              <td className="whitespace-nowrap px-4 py-3 font-semibold">{d.reference || `#${d.id}`}</td>
              <td className="whitespace-nowrap px-4 py-3">{typeLabel(d.document_type)}{d.sub_type ? <span className="text-muted"> / {d.sub_type}</span> : null}</td>
              <td className="max-w-[220px] truncate px-4 py-3 text-muted" title={d.filename}>{d.filename}</td>
              {showOwner && <td className="whitespace-nowrap px-4 py-3">{d.owner_name}</td>}
              <td className="px-4 py-3 tabular-nums">{pct(d.confidence)}</td>
              <td className="px-4 py-3"><RiskBar value={d.risk_score} /></td>
              <td className="px-4 py-3"><StatusBadge status={d.status} /></td>
              <td className="whitespace-nowrap px-4 py-3 text-muted">{fmtDateTime(d.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
