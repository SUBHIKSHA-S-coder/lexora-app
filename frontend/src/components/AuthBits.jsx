import { AnimatePresence, motion } from "framer-motion";
import { CircleAlert, CircleCheck, Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { EASE, Spinner } from "./motion";

/** Kept for compatibility with older pages; the stamp texture is no longer used. */
export function InkFilter() {
  return null;
}

/** Password field with an animated show / hide toggle. */
export function PasswordInput({ value, onChange, autoComplete = "current-password", minLength, id, invalid = false, placeholder }) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <input id={id} className={`field pr-12 ${invalid ? "!border-reject" : ""}`} type={show ? "text" : "password"} required
        minLength={minLength} autoComplete={autoComplete} value={value} onChange={onChange} placeholder={placeholder}
        aria-invalid={invalid || undefined} />
      <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}
        className="absolute right-1.5 top-1/2 grid h-9 w-9 -translate-y-1/2 place-items-center rounded-md text-muted transition-colors hover:bg-subtle hover:text-ink">
        <AnimatePresence mode="wait" initial={false}>
          <motion.span key={show ? "hide" : "show"} initial={{ opacity: 0, rotate: -30, scale: 0.7 }} animate={{ opacity: 1, rotate: 0, scale: 1 }}
            exit={{ opacity: 0, rotate: 30, scale: 0.7 }} transition={{ duration: 0.16 }}>
            {show ? <EyeOff size={17} /> : <Eye size={17} />}
          </motion.span>
        </AnimatePresence>
      </button>
    </div>
  );
}

function Notice({ tone, children }) {
  const Icon = tone === "error" ? CircleAlert : CircleCheck;
  return (
    <AnimatePresence initial={false}>
      {children && (
        <motion.div key={String(children)} role={tone === "error" ? "alert" : "status"}
          initial={{ opacity: 0, y: -6, height: 0 }} animate={{ opacity: 1, y: 0, height: "auto", x: tone === "error" ? [0, -5, 5, -3, 3, 0] : 0 }}
          exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.32, ease: EASE }} className="overflow-hidden">
          <p className={`flex items-start gap-2 rounded-lg border px-3 py-2.5 text-sm ${tone === "error"
            ? "border-reject/20 bg-[#FDF1F3] text-reject" : "border-approve/20 bg-[#EEF8F2] text-approve"}`}>
            <Icon size={16} className="mt-0.5 flex-none" /> <span>{children}</span>
          </p>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export const FormError = ({ children }) => <Notice tone="error">{children}</Notice>;
export const FormSuccess = ({ children }) => <Notice tone="success">{children}</Notice>;

/** Primary submit button with an inline spinner while busy. */
export function SubmitButton({ busy, children, busyText, className = "" }) {
  return (
    <button className={`btn-primary relative w-full py-3 ${className}`} disabled={busy} aria-busy={busy}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={busy ? "busy" : "idle"} className="inline-flex items-center gap-2"
          initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.15 }}>
          {busy && <Spinner />}{busy ? busyText || "Please wait" : children}
        </motion.span>
      </AnimatePresence>
    </button>
  );
}
