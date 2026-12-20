import { AnimatePresence, motion } from "framer-motion";
import { Check } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { FormError, FormSuccess, PasswordInput, SubmitButton } from "../components/AuthBits";
import AuthShell from "../components/AuthShell";
import { EASE } from "../components/motion";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../services/api";
import { signInOptions } from "../services/authService";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/** Where a signed-in user belongs: the page they were sent away from, else their role's dashboard. */
export function homeFor(user) {
  return user?.role === "admin" || user?.role === "senior_admin" ? "/admin" : "/me";
}

function Field({ label, htmlFor, error, children, aside }) {
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <label htmlFor={htmlFor} className="label">{label}</label>
        {aside}
      </div>
      {children}
      <AnimatePresence initial={false}>
        {error && (
          <motion.p initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden pt-1.5 text-[13px] text-reject">{error}</motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

function PasswordRules({ value }) {
  const rules = [["8+ characters", value.length >= 8], ["A letter", /[a-z]/i.test(value)], ["A number", /\d/.test(value)]];
  return (
    <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12.5px]">
      {rules.map(([t, ok]) => (
        <li key={t} className={`flex items-center gap-1.5 transition-colors duration-300 ${ok ? "text-approve" : "text-muted"}`}>
          <motion.span animate={{ scale: ok ? 1 : 0.85, backgroundColor: ok ? "#157A4B" : "#E1E6EE" }}
            className="grid h-4 w-4 place-items-center rounded-full text-white"><Check size={10} strokeWidth={3} /></motion.span>{t}
        </li>
      ))}
    </ul>
  );
}

function LoginForm() {
  const { login } = useAuth();
  const [form, setForm] = useState({ email: "", password: "" });
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const errs = { email: !EMAIL_RE.test(form.email) ? "Enter a valid work email." : "", password: !form.password ? "Enter your password." : "" };

  async function submit(e) {
    e.preventDefault();
    setTouched(true);
    if (errs.email || errs.password) return;
    setBusy(true);
    setError("");
    try {
      await login(form.email.trim(), form.password);       // no portal: the account's role decides the dashboard
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} noValidate className="grid gap-5">
      <Field label="Work email" htmlFor="login-email" error={touched && errs.email}>
        <input id="login-email" className={`field ${touched && errs.email ? "!border-reject" : ""}`} type="email" autoComplete="username" autoFocus
          placeholder="name@company.com" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
      </Field>
      <Field label="Password" htmlFor="login-pw" error={touched && errs.password}
        aside={<Link to="/forgot-password" className="text-[13px] font-medium text-accent hover:underline">Forgot password?</Link>}>
        <PasswordInput id="login-pw" value={form.password} invalid={touched && !!errs.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
      </Field>
      <FormError>{error}</FormError>
      <SubmitButton busy={busy} busyText="Signing in">Sign in</SubmitButton>
    </form>
  );
}

function SignupForm({ allowed }) {
  const { register } = useAuth();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm: "" });
  const [touched, setTouched] = useState({});
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const errs = useMemo(() => ({
    name: form.name.trim().length < 2 ? "Enter your full name." : "",
    email: !EMAIL_RE.test(form.email) ? "Enter a valid work email." : "",
    password: form.password.length < 8 || !/[a-z]/i.test(form.password) || !/\d/.test(form.password) ? "Use at least 8 characters with a letter and a number." : "",
    confirm: form.confirm !== form.password || !form.confirm ? "Passwords do not match." : "",
  }), [form]);
  const show = (k) => (submitted || touched[k]) && errs[k];
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const blur = (k) => () => setTouched((t) => ({ ...t, [k]: true }));

  async function submit(e) {
    e.preventDefault();
    setSubmitted(true);
    if (Object.values(errs).some(Boolean)) return;
    setBusy(true);
    setError("");
    try {
      setOk("Account created. Opening your dashboard…");
      await register({ name: form.name.trim(), email: form.email.trim(), password: form.password, confirm_password: form.confirm });
    } catch (err) {
      setOk("");
      setError(errorMessage(err));
      setBusy(false);
    }
  }
  if (!allowed) {
    return <p className="rounded-lg border border-rule bg-subtle p-4 text-[14.5px] text-muted">Self sign-up is turned off for this workspace. Ask your administrator to create an account for you.</p>;
  }
  return (
    <form onSubmit={submit} noValidate className="grid gap-4">
      <Field label="Full name" htmlFor="su-name" error={show("name")}>
        <input id="su-name" className={`field ${show("name") ? "!border-reject" : ""}`} autoComplete="name" autoFocus value={form.name} onChange={set("name")} onBlur={blur("name")} />
      </Field>
      <Field label="Work email" htmlFor="su-email" error={show("email")}>
        <input id="su-email" className={`field ${show("email") ? "!border-reject" : ""}`} type="email" autoComplete="email" placeholder="name@company.com"
          value={form.email} onChange={set("email")} onBlur={blur("email")} />
      </Field>
      <Field label="Password" htmlFor="su-pw" error={submitted && errs.password}>
        <PasswordInput id="su-pw" value={form.password} onChange={set("password")} autoComplete="new-password" invalid={submitted && !!errs.password} />
        <PasswordRules value={form.password} />
      </Field>
      <Field label="Confirm password" htmlFor="su-pw2" error={show("confirm")}>
        <div onBlur={blur("confirm")}>
          <PasswordInput id="su-pw2" value={form.confirm} onChange={set("confirm")} autoComplete="new-password" invalid={!!show("confirm")} />
        </div>
      </Field>
      <FormError>{error}</FormError>
      <FormSuccess>{ok}</FormSuccess>
      <SubmitButton busy={busy} busyText="Creating account">Create account</SubmitButton>
    </form>
  );
}

/** /login and /signup: one page, two tabs. */
export default function AuthPage({ mode: initial = "login" }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState(initial);
  const [allowed, setAllowed] = useState(true);
  useEffect(() => { setMode(initial); }, [initial]);
  useEffect(() => { signInOptions().then((o) => setAllowed(o.allow_self_registration)).catch(() => {}); }, []);

  if (user) {
    const from = location.state?.from;
    const adminOnly = from && (from.startsWith("/admin") || from === "/activity");
    return <Navigate to={from && (!adminOnly || homeFor(user) === "/admin") ? from : homeFor(user)} replace />;
  }
  const switchTo = (m) => { setMode(m); navigate(m === "login" ? "/login" : "/signup", { replace: true, state: location.state }); };

  return (
    <AuthShell>
      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: EASE }}>
        <h1 className="text-[30px] font-bold leading-tight tracking-[-0.025em]">{mode === "login" ? "Sign in to Lexora" : "Create your account"}</h1>
        <p className="mt-1.5 text-muted">{mode === "login" ? "Use your work email and password." : "Start submitting and tracking documents."}</p>

        <div role="tablist" aria-label="Sign in or sign up" className="mt-7 grid grid-cols-2 rounded-lg bg-paper p-1">
          {[["login", "Sign in"], ["signup", "Sign up"]].map(([k, t]) => (
            <button key={k} role="tab" aria-selected={mode === k} onClick={() => switchTo(k)}
              className={`relative rounded-md py-2 text-[14px] font-semibold transition-colors ${mode === k ? "text-ink" : "text-muted hover:text-ink"}`}>
              {mode === k && <motion.span layoutId="auth-tab" className="absolute inset-0 rounded-md bg-sheet shadow-sm ring-1 ring-rule" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
              <span className="relative">{t}</span>
            </button>
          ))}
        </div>

        <div className="relative mt-7">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={mode} initial={{ opacity: 0, x: mode === "login" ? -16 : 16 }} animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: mode === "login" ? 16 : -16 }} transition={{ duration: 0.25, ease: EASE }}>
              {mode === "login" ? <LoginForm /> : <SignupForm allowed={allowed} />}
            </motion.div>
          </AnimatePresence>
        </div>
        <p className="mt-8 text-center text-[13.5px] text-muted">
          {mode === "login" ? "New to Lexora? " : "Already have an account? "}
          <button className="font-semibold text-accent hover:underline" onClick={() => switchTo(mode === "login" ? "signup" : "login")}>
            {mode === "login" ? "Create an account" : "Sign in"}
          </button>
        </p>
      </motion.div>
    </AuthShell>
  );
}
