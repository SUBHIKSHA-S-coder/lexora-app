import { AnimatePresence, motion } from "framer-motion";
import { Bell, CheckCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import usePolling from "../hooks/usePolling";
import { getNotifications, markAllRead, markRead } from "../services/documentService";
import { timeAgo } from "../utils/format";
import { EASE } from "./motion";
import ThemeToggle from "./ThemeToggle";

const TITLES = {
  "/admin": ["Dashboard", "Live processing, approvals and analytics"],
  "/me": ["Dashboard", "Your documents and their status"],
  "/documents": ["Documents", "Search, filter and export"],
  "/workflow": ["Workflow", "Documents by stage"],
  "/reports": ["Reports", "Volumes, outcomes and processing performance"],
  "/notifications": ["Notifications", "Updates on your documents"],
  "/settings": ["Settings", "Account, security and administration"],
  "/activity": ["Activity log", "Sign-ins and actions across the workspace"],
};
const ADMIN_TITLES = { "/workflow": ["Workflow & approvals", "Documents by stage and the review queue"], "/settings": ["Administration", "Users, departments, policy and security"] };
const EMPLOYEE_TITLES = { "/reports": ["Processing history", "How your documents were handled"] };
const DOT = { success: "bg-approve", danger: "bg-reject", warning: "bg-escalate", info: "bg-accent" };

export default function Navbar() {
  const { pathname } = useLocation();
  const { isAdmin } = useAuth();
  const { openDocument, toast } = useUI();
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const seen = useRef(null);
  const { data: feed, refresh } = usePolling(() => getNotifications(), 6000);
  const notes = feed?.items;
  const unread = feed?.unread ?? 0;
  const [title, sub] = (isAdmin ? ADMIN_TITLES : EMPLOYEE_TITLES)[pathname] || TITLES[pathname] || TITLES[isAdmin ? "/admin" : "/me"];

  // toast new notifications that arrive while the user works elsewhere
  useEffect(() => {
    if (!notes) return;
    if (seen.current) notes.filter((n) => !seen.current.has(n.id) && !n.is_read).slice(0, 2).forEach((n) => toast(n.message));
    seen.current = new Set(notes.map((n) => n.id));
  }, [notes, toast]);

  useEffect(() => {
    const close = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, []);

  return (
    <header className="mb-7 flex flex-wrap items-center justify-between gap-4">
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.22, ease: EASE }}>
          <h1 className="text-[26px] font-bold leading-tight tracking-[-0.025em]">{title}</h1>
          <p className="mt-0.5 text-[14.5px] text-muted">{sub}</p>
        </motion.div>
      </AnimatePresence>
      <div className="relative flex items-center gap-2" ref={box}>
        <ThemeToggle />
        <button onClick={() => setOpen((o) => !o)} aria-label={`Notifications, ${unread} unread`} aria-expanded={open}
          className="relative grid h-10 w-10 place-items-center rounded-lg border border-rule bg-sheet text-ink transition-colors hover:border-[#C9D2DF]">
          <motion.span key={unread} animate={unread ? { rotate: [0, -14, 12, -8, 0] } : {}} transition={{ duration: 0.5 }}><Bell size={18} /></motion.span>
          <AnimatePresence>
            {unread > 0 && (
              <motion.span key="badge" initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }} transition={{ type: "spring", stiffness: 500, damping: 25 }}
                className="absolute -right-1.5 -top-1.5 min-w-5 rounded-full bg-reject px-1.5 text-center text-[11px] font-semibold leading-5 text-white">{unread > 99 ? "99+" : unread}</motion.span>
            )}
          </AnimatePresence>
        </button>
        <AnimatePresence>
          {open && (
            <motion.div initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6, scale: 0.98 }}
              transition={{ duration: 0.18, ease: EASE }} style={{ transformOrigin: "top right" }}
              className="absolute right-0 z-40 mt-2 w-[min(390px,calc(100vw-32px))] overflow-hidden rounded-xl border border-rule bg-sheet shadow-float">
              <div className="flex items-center justify-between border-b border-rule px-4 py-3">
                <h2 className="text-[15px] font-semibold">Notifications</h2>
                {unread > 0 && (
                  <button className="flex items-center gap-1 text-[13px] font-medium text-accent hover:underline" onClick={async () => { await markAllRead(); refresh(); }}>
                    <CheckCheck size={15} /> Mark all read
                  </button>
                )}
              </div>
              <ul className="max-h-[400px] overflow-y-auto">
                {!notes?.length && <li className="px-4 py-8 text-center text-sm text-muted">You're all caught up.</li>}
                {(notes || []).slice(0, 12).map((n, i) => (
                  <motion.li key={n.id} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.02 }}>
                    <button className={`flex w-full gap-3 border-b border-rule/60 px-4 py-3 text-left text-[13.5px] transition-colors hover:bg-subtle ${n.is_read ? "text-muted" : ""}`}
                      onClick={async () => {
                        if (!n.is_read) { await markRead(n.id); refresh(); }
                        if (n.document_id) { openDocument(n.document_id); setOpen(false); }
                      }}>
                      <span className={`mt-1.5 h-2 w-2 flex-none rounded-full ${n.is_read ? "bg-rule" : DOT[n.level] || "bg-accent"}`} />
                      <span className="flex-1">{n.message}<span className="mt-0.5 block text-xs text-muted">{timeAgo(n.created_at)}</span></span>
                    </button>
                  </motion.li>
                ))}
              </ul>
              <Link to="/notifications" onClick={() => setOpen(false)} className="block px-4 py-2.5 text-center text-[13px] font-medium text-accent hover:bg-subtle">View all</Link>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </header>
  );
}
