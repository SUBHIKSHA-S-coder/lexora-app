import { STATUS } from "../utils/format";

export default function StatusBadge({ status }) {
  const s = STATUS[status] || { label: status, pill: "bg-paper text-muted" };
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[12.5px] font-semibold ${s.pill}`}>
      <span className={`h-[7px] w-[7px] rounded-full bg-current ${status === "UNDER_REVIEW" ? "animate-pulse" : ""}`} />
      {s.label}
    </span>
  );
}
