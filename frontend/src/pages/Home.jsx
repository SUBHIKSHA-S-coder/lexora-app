import IntroSplash from "../components/IntroSplash";
import { LayoutGroup, motion } from "framer-motion";
import { ArrowRight, Bot, ChevronDown, FileSearch, GitBranch, History, Lock, ShieldCheck, UserCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import AgentFlow from "../components/AgentFlow";
import Logo from "../components/Logo";
import { CountUp, EASE, Reveal } from "../components/motion";
import { useAuth } from "../context/AuthContext";
import { homeFor } from "./Auth";

/* Public landing page. Everything on it describes the product; the preview is an illustration
   (document names only, no figures), and every button leads to a working page. */

const COLUMNS = ["Submitted", "Processing", "Review", "Approved"];
const CARDS = [
  { id: "a", ref: "INV-10482", type: "Invoice" },
  { id: "b", ref: "CON-3041", type: "Contract" },
  { id: "c", ref: "LV-2207", type: "Leave" },
  { id: "d", ref: "RPT-9015", type: "Report" },
];
// a short loop of where each card sits, so the preview shows documents moving through the workflow
const FRAMES = [
  { a: 0, b: 0, c: 1, d: 3 },
  { a: 1, b: 0, c: 2, d: 3 },
  { a: 1, b: 1, c: 2, d: 3 },
  { a: 3, b: 1, c: 2, d: 3 },
  { a: 3, b: 2, c: 3, d: 3 },
  { a: 3, b: 2, c: 3, d: 0 },
];
const TONE = { 0: "bg-[#EEF1F5] text-pending", 1: "bg-accent-soft text-accent", 2: "bg-[#FFF3DC] text-[#8F5600]", 3: "bg-[#E6F4EC] text-approve" };

function ProductPreview() {
  const [f, setF] = useState(0);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setInterval(() => setF((x) => (x + 1) % FRAMES.length), 1700);
    return () => clearInterval(t);
  }, []);
  const frame = FRAMES[f];
  return (
    <div className="overflow-hidden rounded-2xl border border-rule bg-sheet shadow-float" aria-label="Lexora workflow board preview" role="img">
      <div className="flex items-center gap-2 border-b border-rule bg-subtle px-4 py-3">
        <span className="h-2.5 w-2.5 rounded-full bg-[#E1E6EE]" /><span className="h-2.5 w-2.5 rounded-full bg-[#E1E6EE]" /><span className="h-2.5 w-2.5 rounded-full bg-[#E1E6EE]" />
        <span className="ml-3 text-[12.5px] font-medium text-muted">Workflow</span>
      </div>
      <div className="grid grid-cols-[52px_1fr]">
        <div className="flex flex-col items-center gap-3 bg-ink py-4">
          {[0, 1, 2, 3, 4].map((i) => <span key={i} className={`h-2 w-6 rounded-full ${i === 1 ? "bg-white" : "bg-white/20"}`} />)}
        </div>
        <LayoutGroup>
          <div className="grid grid-cols-4 gap-2.5 p-4">
            {COLUMNS.map((c, ci) => (
              <div key={c} className="min-h-[248px] rounded-lg bg-paper p-2">
                <p className="px-1 pb-2 text-[11.5px] font-semibold text-muted">{c}</p>
                <div className="grid gap-2">
                  {CARDS.filter((k) => frame[k.id] === ci).map((k) => (
                    <motion.div layout layoutId={`card-${k.id}`} key={k.id} transition={{ type: "spring", stiffness: 260, damping: 30 }}
                      className="rounded-md border border-rule bg-sheet p-2.5 shadow-sheet">
                      <p className="text-[12px] font-semibold text-ink">{k.ref}</p>
                      <p className="text-[11px] text-muted">{k.type}</p>
                      <span className={`mt-2 inline-block rounded-full px-1.5 py-px text-[10px] font-semibold ${TONE[ci]}`}>{c}</span>
                    </motion.div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </LayoutGroup>
      </div>
    </div>
  );
}

const FEATURES = [
  [FileSearch, "Document intake", "PDF, Word and scanned files read and indexed on upload."],
  [GitBranch, "Policy-based routing", "Your thresholds and rules decide what is approved, rejected or reviewed."],
  [UserCheck, "Human approvals", "High-value and uncertain items always go to an authorised reviewer."],
  [History, "Complete audit trail", "Every step, decision and sign-in recorded with time and user."],
  [Bot, "Assistant", "Ask about status and decisions in plain language."],
  [ShieldCheck, "Role-based access", "Employees see their own work. Administrators see everything."],
];
const STEPS = [
  ["Intake", "File checks and duplicate detection"],
  ["Understanding", "Text, fields and entities extracted"],
  ["Classification", "Document type with a confidence score"],
  ["Decision", "Rules and risk produce a recommendation"],
  ["Routing", "Approved, rejected or sent to a reviewer"],
];

function Nav() {
  const { user } = useAuth();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    // over the navy hero the bar is transparent with white text; once scrolled past it, it turns white
    const on = () => setScrolled(window.scrollY > window.innerHeight - 80);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  const dark = !scrolled;
  return (
    <header className={`fixed inset-x-0 top-0 z-40 transition-[background-color,box-shadow] duration-300 ${scrolled ? "bg-white/90 shadow-[0_1px_0_var(--color-rule)] backdrop-blur" : "bg-transparent"}`}>
      <nav className="mx-auto flex h-16 max-w-[1180px] items-center gap-8 px-6" aria-label="Main">
        <Link to="/" aria-label="Lexora home"><Logo light={dark} /></Link>
        <div className={`hidden items-center gap-7 text-[14.5px] font-medium md:flex ${dark ? "text-white/70" : "text-muted"}`}>
          {[["#product", "Product"], ["#workflow", "Workflow"], ["#security", "Security"]].map(([h, t]) => (
            <a key={h} href={h} className={`transition-colors ${dark ? "hover:text-white" : "hover:text-ink"}`}>{t}</a>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          {user ? (
            <Link to={homeFor(user)} className={dark ? "btn border-white bg-white text-ink hover:bg-white/90" : "btn-primary"}>Open dashboard</Link>
          ) : (
            <>
              <Link to="/login" className={`btn border-transparent bg-transparent ${dark ? "text-white hover:bg-white/10" : "text-ink hover:bg-paper"}`}>Sign in</Link>
              <Link to="/signup" className={dark ? "btn border-white bg-white text-ink hover:bg-white/90" : "btn-primary"}>Get started</Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

/* Measured results (README "Results"; frozen code, 6 Dec 2026). Count up when scrolled into view. */
const STATS = [
  { value: 99.4, decimals: 1, suffix: "%", label: "Decisions correct", note: "2,000 test documents", warm: false },
  { value: 98.0, decimals: 1, suffix: "%", label: "Correct on scans", note: "665 scanned pages, OCR", warm: true },
  { value: 0, decimals: 0, suffix: "", label: "Risky documents auto-approved", note: "out of 925 risky ones", warm: false },
  { value: 6, decimals: 0, suffix: "", label: "AI agents per document", note: "from intake to notice", warm: true },
];

function Stats() {
  return (
    <section aria-label="Results" className="relative overflow-hidden bg-ink pb-20 pt-4 text-white">
      <div className="mx-auto grid max-w-[1180px] grid-cols-2 gap-4 px-6 lg:grid-cols-4">
        {STATS.map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 26 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-40px" }}
            transition={{ duration: 0.6, ease: EASE, delay: i * 0.1 }} whileHover={{ y: -4 }}
            className="group relative overflow-hidden border border-white/10 bg-white/[.04] px-5 py-6 text-center [clip-path:polygon(0_0,calc(100%-22px)_0,100%_22px,100%_100%,22px_100%,0_calc(100%-22px))]">
            {/* accent lines along the top and bottom edges; the corners are cut by the clip-path */}
            <span className={`absolute left-0 top-0 h-[2px] w-16 ${s.warm ? "bg-[#FFB45E]" : "bg-[#5D8BFF]"}`} />
            <span className={`absolute bottom-0 right-0 h-[2px] w-16 ${s.warm ? "bg-[#FFB45E]" : "bg-[#5D8BFF]"}`} />
            <span className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100 [background:radial-gradient(circle_at_50%_0%,rgb(93_139_255/.18),transparent_70%)]" />
            <div className={`relative text-[clamp(32px,4vw,44px)] font-extrabold leading-none tracking-[-0.03em] ${s.warm ? "text-[#FFB45E]" : "text-[#8FB0FF]"}`}>
              <CountUp value={s.value} decimals={s.decimals} suffix={s.suffix} duration={1.8} />
            </div>
            <p className="relative mt-3 text-[12.5px] font-semibold uppercase tracking-[0.08em] text-white/80">{s.label}</p>
            <p className="relative mt-1 text-[12px] text-white/45">{s.note}</p>
          </motion.div>
        ))}
      </div>
      <p className="mx-auto mt-6 max-w-[1180px] px-6 text-center text-[12px] text-white/40">
        Measured on Lexora's evaluation sets; see the project report for how each number was produced.
      </p>
    </section>
  );
}

export default function Home() {
  return (
    <div className="min-h-full bg-sheet">
      <IntroSplash />
      <Nav />
      <section className="relative flex min-h-[100svh] items-center overflow-hidden bg-ink pt-16 text-white">
        <div className="pointer-events-none absolute inset-0 [background-image:radial-gradient(rgb(143_176_255/.14)_1px,transparent_1px)] [background-size:22px_22px] [mask-image:radial-gradient(ellipse_at_70%_50%,black,transparent_75%)]" />
        {/* the brand word, huge and faint, behind the hero */}
        <motion.span aria-hidden="true"
          className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 select-none whitespace-nowrap text-[clamp(120px,22vw,360px)] font-extrabold leading-none tracking-[-0.05em] text-transparent [-webkit-text-stroke:1.5px_rgb(143_176_255/.13)]"
          initial={{ opacity: 0, letterSpacing: "0.05em" }} animate={{ opacity: 1, letterSpacing: "-0.05em" }}
          transition={{ duration: 1.8, ease: EASE, delay: 0.2 }}>LEXORA</motion.span>
        <div className="relative mx-auto grid w-full max-w-[1180px] items-center gap-12 px-6 py-16 lg:grid-cols-[0.9fr_1.1fr]">
          <div>
            <h1 className="text-[clamp(42px,5.4vw,70px)] font-bold leading-[1.02] tracking-[-0.04em] text-white">
              {["Documents in.", "Decisions out."].map((line, i) => (
                <motion.span key={line} className="block whitespace-nowrap" initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.7, ease: EASE, delay: 0.1 + i * 0.15 }}>{line}</motion.span>
              ))}
            </h1>
            <motion.p className="mt-7 max-w-[40ch] text-[18px] leading-relaxed text-white/70" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, ease: EASE, delay: 0.45 }}>
              Lexora reads every invoice, contract and request, checks it against your policy and routes it for approval.
            </motion.p>
            <motion.div className="mt-10 flex flex-wrap gap-3" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: EASE, delay: 0.6 }}>
              <Link to="/signup" className="btn-accent group px-5 py-3 text-[15px]">Get started <ArrowRight size={17} className="transition-transform group-hover:translate-x-0.5" /></Link>
              <Link to="/login" className="btn border-white/30 bg-transparent px-5 py-3 text-[15px] text-white hover:border-white/60 hover:bg-white/5">Sign in</Link>
            </motion.div>
          </div>
          <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.9, ease: EASE, delay: 0.3 }}>
            <AgentFlow />
          </motion.div>
        </div>
        <a href="#product" aria-label="Scroll to product" className="absolute bottom-6 left-1/2 hidden -translate-x-1/2 text-white/40 transition-colors hover:text-white md:block">
          <motion.span className="block" animate={{ y: [0, 6, 0] }} transition={{ duration: 2, repeat: Infinity }}><ChevronDown size={22} /></motion.span>
        </a>
      </section>

      <Stats />

      <section id="product" className="scroll-mt-16 border-t border-rule bg-paper py-24">
        <div className="mx-auto max-w-[1180px] px-6">
          <Reveal><h2 className="max-w-[22ch] text-[34px] font-bold leading-tight tracking-[-0.03em]">One workspace for every document decision</h2></Reveal>
          <Reveal delay={0.1} className="mt-10 hidden sm:block"><ProductPreview /></Reveal>
          <div className="mt-10 grid gap-px overflow-hidden rounded-xl border border-rule bg-rule sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(([Icon, title, text], i) => (
              <Reveal key={title} delay={i * 0.05} className="group bg-sheet p-7 transition-colors duration-300 hover:bg-subtle">
                <Icon size={22} strokeWidth={1.7} className="text-accent transition-transform duration-300 group-hover:-translate-y-0.5" />
                <h3 className="mt-5 text-[17px] font-semibold">{title}</h3>
                <p className="mt-1.5 text-[14.5px] text-muted">{text}</p>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <section id="workflow" className="scroll-mt-16 py-24">
        <div className="mx-auto max-w-[1180px] px-6">
          <Reveal><h2 className="text-[34px] font-bold tracking-[-0.03em]">How a document moves</h2></Reveal>
          <ol className="relative mt-12 grid gap-8 md:grid-cols-5 md:gap-5">
            <motion.span className="absolute left-0 right-0 top-[19px] hidden h-px origin-left bg-rule md:block" initial={{ scaleX: 0 }}
              whileInView={{ scaleX: 1 }} viewport={{ once: true }} transition={{ duration: 1.2, ease: EASE }} />
            {STEPS.map(([t, d], i) => (
              <Reveal as="li" key={t} delay={0.15 + i * 0.1} className="relative">
                <span className="relative grid h-10 w-10 place-items-center rounded-full border border-rule bg-sheet text-[14px] font-semibold text-ink shadow-sheet">{i + 1}</span>
                <h3 className="mt-4 text-[16px] font-semibold">{t}</h3>
                <p className="mt-1 text-[14px] text-muted">{d}</p>
              </Reveal>
            ))}
          </ol>
        </div>
      </section>

      <section id="security" className="scroll-mt-16 bg-ink py-20 text-white">
        <div className="mx-auto grid max-w-[1180px] gap-10 px-6 md:grid-cols-[1fr_1.2fr] md:items-center">
          <Reveal>
            <Lock size={26} strokeWidth={1.7} className="text-[#8FB0FF]" />
            <h2 className="mt-5 text-[34px] font-bold leading-tight tracking-[-0.03em] text-white">Built for controlled environments</h2>
          </Reveal>
          <Reveal delay={0.1}>
            <ul className="grid gap-4 text-[15.5px] text-white/75 sm:grid-cols-2">
              {["Hashed passwords and server-side sessions", "Role-based access to every record", "Sign-in history with lockout protection", "Audit log of every action and decision"].map((t) => (
                <li key={t} className="flex gap-3"><span className="mt-2 h-1.5 w-1.5 flex-none rounded-full bg-[#8FB0FF]" />{t}</li>
              ))}
            </ul>
          </Reveal>
        </div>
      </section>

      <section className="py-24">
        <Reveal className="mx-auto max-w-[1180px] px-6 text-center">
          <h2 className="text-[34px] font-bold tracking-[-0.03em]">Start processing documents today</h2>
          <div className="mt-8 flex justify-center gap-3">
            <Link to="/signup" className="btn-accent px-5 py-3">Create an account</Link>
            <Link to="/login" className="btn-ghost px-5 py-3">Sign in</Link>
          </div>
        </Reveal>
      </section>

      <footer className="border-t border-rule">
        <div className="mx-auto flex max-w-[1180px] flex-wrap items-center gap-x-8 gap-y-4 px-6 py-8 text-[14px] text-muted">
          <Logo size={24} />
          <a href="#product" className="hover:text-ink">Product</a>
          <a href="#workflow" className="hover:text-ink">Workflow</a>
          <a href="#security" className="hover:text-ink">Security</a>
          <Link to="/login" className="hover:text-ink">Sign in</Link>
          <span className="ml-auto">© {new Date().getFullYear()} Lexora</span>
        </div>
      </footer>
    </div>
  );
}
