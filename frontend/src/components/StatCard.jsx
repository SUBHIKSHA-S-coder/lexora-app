import { motion } from "framer-motion";
import { CountUp, fadeUp, Skeleton } from "./motion";

/** KPI tile: animated value, label, optional status colour. Shows a skeleton until data arrives. */
export default function StatCard({ label, value, suffix = "", accent, decimals, i = 0, hint }) {
  return (
    <motion.div variants={fadeUp} custom={i} whileHover={{ y: -2 }} transition={{ type: "spring", stiffness: 400, damping: 30 }}
      className="relative overflow-hidden rounded-xl border border-rule bg-sheet px-5 py-4 shadow-sheet">
      <span className="flex items-center gap-2 text-[13px] font-medium text-muted">
        {accent && <span className="h-2 w-2 rounded-full" style={{ background: accent }} />}{label}
      </span>
      {value === undefined ? <Skeleton className="mt-2.5 h-8 w-20" /> : (
        <CountUp value={value} suffix={suffix} decimals={decimals} className="mt-1.5 block text-[30px] font-bold leading-tight tracking-[-0.03em]" />
      )}
      {hint && <span className="text-[12px] text-muted">{hint}</span>}
    </motion.div>
  );
}

export function StatStrip({ children }) {
  return (
    <motion.div initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: 0.05 } } }}
      className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {children}
    </motion.div>
  );
}
