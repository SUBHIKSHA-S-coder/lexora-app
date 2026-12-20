import { motion } from "framer-motion";
import { Link } from "react-router-dom";
import Logo from "./Logo";
import { EASE } from "./motion";

const STEPS = ["Intake", "Understand", "Classify", "Validate", "Decide", "Route"];

/** A document card travelling through the processing steps. Illustrative only: no figures. */
function PipelineIllustration() {
  return (
    <div className="relative mt-12 max-w-[420px]" aria-hidden="true">
      <div className="absolute left-[15px] top-3 bottom-3 w-px bg-white/15" />
      <ol className="grid gap-4">
        {STEPS.map((s, i) => (
          <motion.li key={s} className="relative flex items-center gap-4 text-[14px] text-white/70"
            initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.25 + i * 0.07, duration: 0.5, ease: EASE }}>
            <motion.span className="relative z-[1] grid h-[31px] w-[31px] place-items-center rounded-full border border-white/20 bg-ink text-[12px] font-semibold"
              animate={{ borderColor: ["rgba(255,255,255,.2)", "rgba(91,140,255,1)", "rgba(255,255,255,.2)"], color: ["#B9C4DA", "#FFFFFF", "#B9C4DA"] }}
              transition={{ duration: 1.2, delay: 1 + i * 0.6, repeat: Infinity, repeatDelay: STEPS.length * 0.6 - 1.2 }}>
              {i + 1}
            </motion.span>
            {s}
          </motion.li>
        ))}
      </ol>
      <motion.div className="absolute left-[200px] top-0 h-[31px] rounded-md bg-white px-3 text-[12.5px] font-semibold leading-[31px] text-ink shadow-lg"
        animate={{ y: STEPS.map((_, i) => i * 47) }} transition={{ duration: STEPS.length * 0.6, delay: 1, repeat: Infinity, ease: "easeInOut", times: STEPS.map((_, i) => i / (STEPS.length - 1)) }}
        >
        INV-10482.pdf
      </motion.div>
    </div>
  );
}

/** Two-column frame for sign in, sign up and password recovery. */
export default function AuthShell({ children }) {
  return (
    <div className="grid min-h-full lg:grid-cols-[minmax(420px,5fr)_7fr]">
      <aside className="relative hidden overflow-hidden bg-ink px-12 py-10 text-white lg:flex lg:flex-col">
        <div className="pointer-events-none absolute inset-0 opacity-60 [background-image:linear-gradient(rgb(255_255_255/.04)_1px,transparent_1px),linear-gradient(90deg,rgb(255_255_255/.04)_1px,transparent_1px)] [background-size:44px_44px]" />
        <Link to="/" className="relative w-fit"><Logo light /></Link>
        <div className="relative my-auto">
          <motion.h2 className="max-w-[16ch] text-[40px] font-bold leading-[1.08] tracking-[-0.03em] text-white"
            initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: EASE }}>
            Every document, decided with a clear record.
          </motion.h2>
          <PipelineIllustration />
        </div>
        <p className="relative text-[13px] text-white/50">© {new Date().getFullYear()} Lexora</p>
      </aside>
      <main className="flex min-h-full flex-col bg-sheet px-6 py-8 sm:px-10">
        <div className="flex items-center justify-between lg:justify-end">
          <Link to="/" className="lg:hidden"><Logo /></Link>
          <Link to="/" className="text-sm text-muted transition-colors hover:text-ink">Back to home</Link>
        </div>
        <div className="mx-auto my-auto w-full max-w-[420px] py-10">{children}</div>
      </main>
    </div>
  );
}
