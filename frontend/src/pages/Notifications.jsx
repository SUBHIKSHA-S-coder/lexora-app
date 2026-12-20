import { AnimatePresence, motion } from "framer-motion";
import { CheckCheck } from "lucide-react";
import { Segmented } from "../components/DataTable";
import { Skeleton } from "../components/motion";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import { getNotifications, markAllRead, markRead } from "../services/documentService";
import { fmtDateTime } from "../utils/format";
import { useState } from "react";

const DOT = { success: "bg-approve", danger: "bg-reject", warning: "bg-escalate", info: "bg-accent" };

/** Full notification history (latest 200), stored in the notifications table. */
export default function Notifications() {
  const { openDocument } = useUI();
  const [filter, setFilter] = useState("all");
  const { data, refresh } = usePolling(() => getNotifications({ limit: 200, unread_only: filter === "unread" }), 8000, [filter]);
  const items = data?.items;
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented label="Show" value={filter} onChange={setFilter} options={[["all", "All"], ["unread", `Unread${data?.unread ? ` (${data.unread})` : ""}`]]} />
        {data?.unread > 0 && (
          <button className="btn-ghost ml-auto" onClick={async () => { await markAllRead(); refresh(); }}><CheckCheck size={16} /> Mark all read</button>
        )}
      </div>
      <section className="sheet overflow-hidden">
        {!items ? (
          <div className="grid gap-4 p-5">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
        ) : !items.length ? (
          <p className="px-5 py-14 text-center text-muted">{filter === "unread" ? "No unread notifications." : "No notifications yet."}</p>
        ) : (
          <ul>
            <AnimatePresence initial={false}>
              {items.map((n, i) => (
                <motion.li key={n.id} layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0 }} transition={{ delay: Math.min(i, 12) * 0.02 }}>
                  <button onClick={async () => { if (!n.is_read) { await markRead(n.id); refresh(); } if (n.document_id) openDocument(n.document_id); }}
                    className="flex w-full items-start gap-3.5 border-b border-rule/70 px-5 py-4 text-left transition-colors hover:bg-subtle">
                    <span className={`mt-1.5 h-2 w-2 flex-none rounded-full ${n.is_read ? "bg-rule" : DOT[n.level] || "bg-accent"}`} />
                    <span className={`flex-1 text-[14.5px] ${n.is_read ? "text-muted" : "font-medium"}`}>{n.message}</span>
                    <time className="whitespace-nowrap text-[13px] text-muted">{fmtDateTime(n.created_at)}</time>
                  </button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </section>
    </div>
  );
}
