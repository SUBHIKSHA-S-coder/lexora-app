import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/** Accessible modal: focus moves in, Escape closes, the page behind is inert to clicks. */
export function Modal({ open, title, onClose, children, width = 480 }) {
  const box = useRef(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement;
    box.current?.querySelector("input, textarea, select, button")?.focus();
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("keydown", esc); prev?.focus?.(); };
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div key="overlay" className="fixed inset-0 z-[70] grid place-items-center bg-ink/40 p-4 backdrop-blur-[2px]"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
          <motion.div ref={box} role="dialog" aria-modal="true" aria-label={title} className="w-full rounded-xl border border-rule bg-sheet shadow-float" style={{ maxWidth: width }}
            initial={{ opacity: 0, y: 12, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}>
            <header className="flex items-center justify-between border-b border-rule px-5 py-4">
              <h2 className="text-[17px] font-semibold">{title}</h2>
              <button onClick={onClose} aria-label="Close" className="grid h-8 w-8 place-items-center rounded-md text-muted transition-colors hover:bg-paper hover:text-ink"><X size={18} /></button>
            </header>
            <div className="p-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/**
 * Confirmation for destructive actions. `confirmText` is the button label ("Delete permanently");
 * `typeToConfirm` asks the person to type a word first for irreversible actions.
 */
export function ConfirmDialog({ open, title, message, confirmText = "Confirm", danger = false, typeToConfirm, onConfirm, onClose }) {
  const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState("");
  useEffect(() => { if (open) { setTyped(""); setBusy(false); } }, [open]);
  const ok = !typeToConfirm || typed.trim().toLowerCase() === typeToConfirm.toLowerCase();
  return (
    <Modal open={open} title={title} onClose={onClose}>
      <div className="text-[15px] text-fg">{message}</div>
      {typeToConfirm && (
        <label className="mt-4 block">
          <span className="label">Type <b className="font-mono text-fg">{typeToConfirm}</b> to continue</span>
          <input className="field" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
        </label>
      )}
      <div className="mt-6 flex justify-end gap-2">
        <button className="btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
        <button className={danger ? "btn border-reject bg-reject text-white hover:brightness-110" : "btn-primary"} disabled={busy || !ok}
          onClick={async () => { setBusy(true); try { await onConfirm(); onClose(); } finally { setBusy(false); } }}>
          {busy ? "Working…" : confirmText}
        </button>
      </div>
    </Modal>
  );
}
