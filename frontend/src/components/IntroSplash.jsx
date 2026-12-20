import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useEffect, useState } from "react";

/**
 * Opening title on the landing page: the letters of LEXORA are drawn by streaks of blue and amber light,
 * sparks fly off, the word lights up, and the curtain lifts onto the page.
 * Once per browser session, about 2.6 s, skipped by any click or key, and never shown with reduced motion.
 */
const KEY = "lexora-intro-seen";
const WORD = "LEXORA";

// fixed "random" sparks, so every visit looks the same and nothing re-renders
const SPARKS = Array.from({ length: 34 }, (_, i) => {
  const a = (i * 137.508) % 360, r = 120 + ((i * 53) % 260);
  return {
    x: Math.cos((a * Math.PI) / 180) * r, y: Math.sin((a * Math.PI) / 180) * r * 0.55,
    size: 2 + (i % 3), delay: 0.35 + (i % 12) * 0.07, warm: i % 3 !== 0,
  };
});

function seen() {
  try { return sessionStorage.getItem(KEY) === "1"; } catch { return true; }
}

export default function IntroSplash() {
  const reduce = useReducedMotion();
  const [show, setShow] = useState(() => !seen());
  useEffect(() => {
    if (!show) return;
    if (reduce) { setShow(false); return; }
    try { sessionStorage.setItem(KEY, "1"); } catch { /* shown again next time: harmless */ }
    const done = () => setShow(false);
    const t = setTimeout(done, 2600);
    window.addEventListener("pointerdown", done, { once: true });
    window.addEventListener("keydown", done, { once: true });
    document.body.style.overflow = "hidden";
    return () => {
      clearTimeout(t);
      window.removeEventListener("pointerdown", done);
      window.removeEventListener("keydown", done);
      document.body.style.overflow = "";
    };
  }, [show, reduce]);

  return (
    <AnimatePresence>
      {show && !reduce && (
        <motion.div key="intro" className="fixed inset-0 z-[90] grid place-items-center overflow-hidden bg-[#040A17]"
          exit={{ opacity: 0, scale: 1.08, filter: "blur(6px)" }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
          role="presentation" aria-hidden="true">
          {/* soft glow behind the word */}
          <motion.div className="absolute h-[60vh] w-[90vw] rounded-full bg-[radial-gradient(ellipse,rgb(93_139_255/.22),transparent_65%)]"
            initial={{ opacity: 0, scale: 0.6 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 1.6, ease: "easeOut" }} />

          <div className="relative">
            <svg viewBox="0 0 900 220" className="w-[min(86vw,900px)] overflow-visible">
              <defs>
                <filter id="intro-glow" x="-20%" y="-50%" width="140%" height="200%">
                  <feGaussianBlur stdDeviation="5" result="b" />
                  <feMerge><feMergeNode in="b" /><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
                </filter>
                <linearGradient id="intro-fill" x1="0" x2="1" y1="0" y2="1">
                  <stop offset="0" stopColor="#FFFFFF" />
                  <stop offset="1" stopColor="#BFD1FF" />
                </linearGradient>
              </defs>
              {WORD.split("").map((ch, i) => {
                const x = 75 + i * 150;
                const common = { x, y: 165, textAnchor: "middle", fontSize: 190, fontWeight: 800, letterSpacing: "-4", fontFamily: "inherit" };
                return (
                  <g key={ch + i}>
                    {/* amber streak, then blue streak, drawn along the letter outline */}
                    <motion.text {...common} fill="none" stroke="#FFB45E" strokeWidth="2.2" filter="url(#intro-glow)"
                      strokeDasharray="700" initial={{ strokeDashoffset: 700, opacity: 1 }}
                      animate={{ strokeDashoffset: [700, 0], opacity: [1, 1, 0.15] }}
                      transition={{ duration: 1.3, delay: 0.1 + i * 0.09, ease: "easeInOut", times: [0, 0.8, 1] }}>{ch}</motion.text>
                    <motion.text {...common} fill="none" stroke="#5D8BFF" strokeWidth="3" filter="url(#intro-glow)"
                      strokeDasharray="160 540" initial={{ strokeDashoffset: 0 }} animate={{ strokeDashoffset: -700 }}
                      transition={{ duration: 1.5, delay: 0.25 + i * 0.09, ease: "easeInOut" }}>{ch}</motion.text>
                    {/* the letter lights up */}
                    <motion.text {...common} fill="url(#intro-fill)" initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                      transition={{ duration: 0.5, delay: 1.25 + i * 0.06 }}>{ch}</motion.text>
                  </g>
                );
              })}
            </svg>

            {/* sparks */}
            {SPARKS.map((s, i) => (
              <motion.span key={i} className="absolute left-1/2 top-1/2 rounded-full"
                style={{ width: s.size, height: s.size, background: s.warm ? "#FFB45E" : "#8FB0FF", boxShadow: `0 0 8px ${s.warm ? "#FF9A3D" : "#5D8BFF"}` }}
                initial={{ x: 0, y: 0, opacity: 0, scale: 0.4 }}
                animate={{ x: s.x, y: s.y, opacity: [0, 1, 0], scale: [0.4, 1, 0.3] }}
                transition={{ duration: 1.3, delay: s.delay, ease: "easeOut" }} />
            ))}

            <motion.p className="mt-2 text-center text-[13px] font-medium tracking-[0.3em] text-white/60"
              initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.5, duration: 0.5 }}>
              INTELLIGENT DOCUMENT WORKFLOW
            </motion.p>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
