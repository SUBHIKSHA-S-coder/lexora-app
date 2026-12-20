import { motion } from "framer-motion";
import { CircleCheck } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { FormError, PasswordInput, SubmitButton } from "../components/AuthBits";
import AuthShell from "../components/AuthShell";
import { EASE } from "../components/motion";
import { errorMessage } from "../services/api";
import { resetPassword } from "../services/authService";

/** Step 2 of recovery: the page the emailed link opens. The token works once and expires. */
export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (pw.length < 8 || !/[a-z]/i.test(pw) || !/\d/.test(pw)) return setError("Use at least 8 characters with a letter and a number.");
    if (pw !== pw2) return setError("Passwords do not match.");
    setBusy(true);
    setError("");
    try {
      await resetPassword(token, pw);
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <motion.div key={done ? "done" : "form"} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: EASE }}>
        {!token ? (
          <>
            <h1 className="text-[30px] font-bold tracking-[-0.025em]">Link not valid</h1>
            <p className="mt-2 text-muted">Open the link from your reset email, or request a new one.</p>
            <Link to="/forgot-password" className="btn-primary mt-7 w-full py-3">Request a new link</Link>
          </>
        ) : done ? (
          <>
            <motion.span initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 380, damping: 22 }}
              className="grid h-12 w-12 place-items-center rounded-full bg-[#E6F4EC] text-approve"><CircleCheck size={26} /></motion.span>
            <h1 className="mt-5 text-[30px] font-bold tracking-[-0.025em]">Password updated</h1>
            <p className="mt-2 text-muted">Sign in with your new password. Other devices have been signed out.</p>
            <Link to="/login" className="btn-primary mt-7 w-full py-3">Sign in</Link>
          </>
        ) : (
          <>
            <h1 className="text-[30px] font-bold tracking-[-0.025em]">Choose a new password</h1>
            <p className="mt-1.5 text-muted">At least 8 characters, with a letter and a number.</p>
            <form onSubmit={submit} className="mt-7 grid gap-5">
              <div><label htmlFor="np1" className="label">New password</label><PasswordInput id="np1" value={pw} onChange={(e) => setPw(e.target.value)} minLength={8} autoComplete="new-password" /></div>
              <div><label htmlFor="np2" className="label">Confirm password</label><PasswordInput id="np2" value={pw2} onChange={(e) => setPw2(e.target.value)} minLength={8} autoComplete="new-password" /></div>
              <FormError>{error}</FormError>
              {/expired|already been used/.test(error) && <Link to="/forgot-password" className="btn-ghost w-full">Request a new link</Link>}
              <SubmitButton busy={busy} busyText="Saving">Update password</SubmitButton>
            </form>
          </>
        )}
      </motion.div>
    </AuthShell>
  );
}
