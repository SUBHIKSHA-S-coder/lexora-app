import { motion } from "framer-motion";
import { ArrowLeft, MailCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { FormError, SubmitButton } from "../components/AuthBits";
import AuthShell from "../components/AuthShell";
import { EASE } from "../components/motion";
import { errorMessage } from "../services/api";
import { forgotPassword } from "../services/authService";

/** Step 1 of recovery: request a single-use, time-limited reset link. */
export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setSent(await forgotPassword(email.trim(), "employee"));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const devLink = sent?.dev_reset_link ? new URL(sent.dev_reset_link) : null;

  return (
    <AuthShell>
      <Link to="/login" className="inline-flex items-center gap-1.5 text-sm font-medium text-muted transition-colors hover:text-ink"><ArrowLeft size={16} /> Back to sign in</Link>
      <motion.div key={sent ? "sent" : "ask"} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: EASE }} className="mt-8">
        {!sent ? (
          <>
            <h1 className="text-[30px] font-bold leading-tight tracking-[-0.025em]">Reset your password</h1>
            <p className="mt-1.5 text-muted">We'll email you a link to choose a new one.</p>
            <form onSubmit={submit} className="mt-7 grid gap-5">
              <div>
                <label htmlFor="fp-email" className="label">Work email</label>
                <input id="fp-email" className="field" type="email" required autoFocus placeholder="name@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <FormError>{error}</FormError>
              <SubmitButton busy={busy} busyText="Sending link">Send reset link</SubmitButton>
            </form>
          </>
        ) : (
          <>
            <motion.span initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 380, damping: 22 }}
              className="grid h-12 w-12 place-items-center rounded-full bg-accent-soft text-accent"><MailCheck size={24} /></motion.span>
            <h1 className="mt-5 text-[30px] font-bold leading-tight tracking-[-0.025em]">Check your email</h1>
            <p className="mt-2 text-muted">{sent.message}</p>
            {devLink && (
              <div className="mt-6 rounded-lg border border-rule bg-subtle p-4 text-sm">
                <p className="font-semibold">Email delivery is not configured</p>
                <p className="mt-1 text-muted">This workspace has no mail server yet, so the reset link is shown here instead.</p>
                <Link className="btn-primary mt-3 w-full" to={devLink.pathname + devLink.search}>Open reset link</Link>
              </div>
            )}
            <Link to="/login" className="btn-ghost mt-4 w-full">Back to sign in</Link>
          </>
        )}
      </motion.div>
    </AuthShell>
  );
}
