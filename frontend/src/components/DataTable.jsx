import { motion } from "framer-motion";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import { useId } from "react";

/**
 * Server-driven table: sorting, paging and row selection are controlled by the page,
 * which passes them to the API (nothing is sorted or sliced in the browser).
 *
 * columns: [{ key, header, render?(row), sortKey?, className?, nowrap? }]
 */
export default function DataTable({
  columns, rows, total = rows?.length ?? 0, page = 1, pageSize = 25, onPage, onPageSize, sort, onSort,
  loading = false, empty = "Nothing to show.", onRowClick, selectable = false, selected = [], onSelect, rowKey = "id",
}) {
  const ids = (rows || []).map((r) => r[rowKey]);
  const allOn = ids.length > 0 && ids.every((i) => selected.includes(i));
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const toggleSort = (k) => onSort?.(sort === k ? `-${k}` : sort === `-${k}` ? k : `-${k}`);
  const from = total ? (page - 1) * pageSize + 1 : 0;

  return (
    <div className="sheet overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-[13px] text-muted">
              {selectable && (
                <th className="w-10 border-b border-rule bg-subtle px-4 py-3">
                  <input type="checkbox" aria-label="Select all on this page" checked={allOn}
                    onChange={() => onSelect?.(allOn ? selected.filter((i) => !ids.includes(i)) : [...new Set([...selected, ...ids])])} />
                </th>
              )}
              {columns.map((c) => {
                const active = !!(c.sortKey && sort) && (sort === c.sortKey || sort === `-${c.sortKey}`);
                return (
                  <th key={c.key} className={`whitespace-nowrap border-b border-rule bg-subtle px-3 py-3 first:pl-4 font-semibold ${c.className || ""}`}
                    aria-sort={active ? (sort.startsWith("-") ? "descending" : "ascending") : undefined}>
                    {c.sortKey && onSort ? (
                      <button className={`inline-flex items-center gap-1 hover:text-ink ${active ? "text-ink" : ""}`} onClick={() => toggleSort(c.sortKey)}>
                        {c.header}
                        {active && (sort.startsWith("-") ? <ArrowDown size={13} /> : <ArrowUp size={13} />)}
                      </button>
                    ) : c.header}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className={loading ? "opacity-60 transition-opacity" : ""}>
            {loading && !rows?.length && [...Array(5)].map((_, i) => (
              <tr key={`sk${i}`} className="border-b border-[#EEF1F5]">
                {selectable && <td className="px-4 py-3" />}
                {columns.map((c) => <td key={c.key} className="px-4 py-3"><span className="skeleton block h-3 w-3/4" /></td>)}
              </tr>
            ))}
            {!loading && !rows?.length && (
              <tr><td colSpan={columns.length + (selectable ? 1 : 0)} className="px-4 py-12 text-center text-muted">{empty}</td></tr>
            )}
            {(rows || []).map((r) => {
              const on = selected.includes(r[rowKey]);
              return (
                <motion.tr key={r[rowKey]} tabIndex={onRowClick ? 0 : undefined} layout="position"
                  initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.25 }}
                  onClick={() => onRowClick?.(r)} onKeyDown={(e) => e.key === "Enter" && onRowClick?.(r)}
                  className={`border-b border-[#EEF1F5] transition-colors ${onRowClick ? "cursor-pointer hover:bg-subtle" : ""} ${on ? "bg-accent-soft" : ""}`}>
                  {selectable && (
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label="Select row" checked={on}
                        onChange={() => onSelect?.(on ? selected.filter((i) => i !== r[rowKey]) : [...selected, r[rowKey]])} />
                    </td>
                  )}
                  {columns.map((c) => (
                    <td key={c.key} className={`px-3 py-3 first:pl-4 ${c.nowrap !== false ? "whitespace-nowrap" : ""} ${c.className || ""}`}>
                      {c.render ? c.render(r) : r[c.key] ?? "-"}
                    </td>
                  ))}
                </motion.tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {onPage && (
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-rule px-4 py-2.5 text-sm text-muted">
          <span className="tabular-nums">{from}–{Math.min(page * pageSize, total)} of {total.toLocaleString()}</span>
          <div className="flex items-center gap-3">
            {onPageSize && (
              <label className="flex items-center gap-2">Rows
                <select className="rounded-md border border-rule bg-sheet px-2 py-1" value={pageSize} onChange={(e) => onPageSize(Number(e.target.value))}>
                  {[10, 25, 50, 100].map((n) => <option key={n}>{n}</option>)}
                </select>
              </label>
            )}
            <span className="tabular-nums">Page {page} of {pages}</span>
            <button className="grid h-8 w-8 place-items-center rounded-md border border-rule bg-sheet disabled:opacity-40" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft size={16} /></button>
            <button className="grid h-8 w-8 place-items-center rounded-md border border-rule bg-sheet disabled:opacity-40" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight size={16} /></button>
          </div>
        </footer>
      )}
    </div>
  );
}

/** Small filter bar segment control. */
export function Segmented({ value, onChange, options, label }) {
  const id = useId();
  return (
    <div role="group" aria-label={label} className="inline-flex w-fit flex-wrap rounded-lg border border-rule bg-sheet p-1">
      {options.map(([k, v]) => (
        <button key={k} onClick={() => onChange(k)} aria-pressed={value === k}
          className={`relative rounded-md px-3 py-1.5 text-[13.5px] font-medium transition-colors ${value === k ? "text-white" : "text-muted hover:text-ink"}`}>
          {value === k && <motion.span layoutId={`seg-${id}`} className="absolute inset-0 rounded-md bg-ink" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
          <span className="relative">{v}</span>
        </button>
      ))}
    </div>
  );
}
