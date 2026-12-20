import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";
import { downloadFile, errorMessage } from "../services/api";
import { Spinner } from "./motion";

const FORMATS = [
  { key: "csv", label: "CSV", icon: Download },
  { key: "xlsx", label: "Excel", icon: FileSpreadsheet },
  { key: "pdf", label: "PDF", icon: FileText },
];

/** Export the documents the current filters show (only what this account may see) as CSV, Excel or a PDF report. */
export default function ExportMenu({ params = {}, toast }) {
  const [busy, setBusy] = useState(null);
  async function run(format) {
    setBusy(format);
    try {
      await downloadFile("/api/reports/export", null, { params: { ...params, format } });
      toast?.(`${FORMATS.find((f) => f.key === format).label} export downloaded`);
    } catch (e) {
      toast?.(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <div role="group" aria-label="Export" className="inline-flex overflow-hidden rounded-lg border border-rule bg-sheet">
      <span className="hidden items-center pl-3 pr-1 text-[13px] text-muted sm:flex">Export</span>
      {FORMATS.map(({ key, label, icon: Icon }) => (
        <button key={key} onClick={() => run(key)} disabled={!!busy} title={`Export as ${label}`}
          className="inline-flex items-center gap-1.5 border-l border-rule px-3 py-2.5 text-[13.5px] font-medium text-ink transition-colors first-of-type:border-l-0 hover:bg-subtle disabled:opacity-60 sm:first-of-type:border-l">
          {busy === key ? <Spinner size={14} /> : <Icon size={15} />}{label}
        </button>
      ))}
    </div>
  );
}
