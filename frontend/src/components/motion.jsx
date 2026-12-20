import { animate, motion, useInView, useReducedMotion } from "framer-motion";
import { useEffect, useRef, useState } from "react";

/* Shared motion language: short, eased, purposeful. Reduced-motion users get instant changes
   (MotionConfig reducedMotion="user" in main.jsx turns transforms off for them). */
export const EASE = [0.22, 1, 0.36, 1];
export const fadeUp = {
  hidden: { opacity: 0, y: 14 },
  show: (i = 0) => ({ opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE, delay: i * 0.06 } }),
};

/** Fades and lifts its children when they scroll into view (once). */
export function Reveal({ children, delay = 0, className = "", as = "div", y = 16 }) {
  const Tag = motion[as];
  return (
    <Tag className={className} initial={{ opacity: 0, y }} whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.55, ease: EASE, delay }}>
      {children}
    </Tag>
  );
}

/** Staggers direct children that use the `fadeUp` variants. */
export function Stagger({ children, className = "", as = "div", gap = 0.06 }) {
  const Tag = motion[as];
  return (
    <Tag className={className} initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: gap } } }}>
      {children}
    </Tag>
  );
}

/** Wrapper for each routed page: a quick fade/lift on enter. */
export function Page({ children, className = "" }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.28, ease: EASE }}>
      {children}
    </motion.div>
  );
}

/** Animated number: counts from the previous value to the new one when it changes or scrolls into view. */
export function CountUp({ value, decimals, suffix = "", className = "", duration = 0.9 }) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();
  const from = useRef(0);
  const to = Number(value ?? 0);
  const places = decimals ?? (Number.isInteger(to) ? 0 : 1);
  const [shown, setShown] = useState(reduce ? to : 0);
  useEffect(() => {
    if (!inView) return;
    if (reduce) { setShown(to); from.current = to; return; }
    const c = animate(from.current, to, { duration, ease: EASE, onUpdate: (v) => setShown(v) });
    from.current = to;
    return () => c.stop();
  }, [to, inView, reduce]);
  return (
    <span ref={ref} className={`tabular-nums ${className}`}>
      {value == null ? "–" : `${Number(shown).toLocaleString("en-IN", { minimumFractionDigits: places, maximumFractionDigits: places })}${suffix}`}
    </span>
  );
}

export function Skeleton({ className = "h-4 w-full" }) {
  return <span aria-hidden="true" className={`skeleton block ${className}`} />;
}

export function Spinner({ size = 16, className = "" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={`spin ${className}`} aria-hidden="true">
      <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity=".25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}
