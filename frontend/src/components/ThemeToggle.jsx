import { AnimatePresence, motion } from "framer-motion";
import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { getTheme, setTheme, THEME_EVENT } from "../utils/theme";

/** Switches between the light and the dark theme; the choice is remembered in this browser. */
export default function ThemeToggle({ className = "" }) {
  const [theme, set] = useState(getTheme);
  useEffect(() => {
    const sync = () => set(getTheme());
    window.addEventListener(THEME_EVENT, sync);
    return () => window.removeEventListener(THEME_EVENT, sync);
  }, []);
  const dark = theme === "dark";
  function toggle() {
    const next = dark ? "light" : "dark";
    setTheme(next);
    set(next);
  }
  return (
    <button onClick={toggle} aria-label={dark ? "Switch to the light theme" : "Switch to the dark theme"} title={dark ? "Light theme" : "Dark theme"}
      className={`relative grid h-10 w-10 place-items-center overflow-hidden rounded-lg border border-rule bg-sheet text-ink transition-colors hover:border-[#C9D2DF] ${className}`}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={theme} initial={{ opacity: 0, rotate: -60, scale: 0.6 }} animate={{ opacity: 1, rotate: 0, scale: 1 }}
          exit={{ opacity: 0, rotate: 60, scale: 0.6 }} transition={{ duration: 0.22 }}>
          {dark ? <Sun size={18} /> : <Moon size={18} />}
        </motion.span>
      </AnimatePresence>
    </button>
  );
}
