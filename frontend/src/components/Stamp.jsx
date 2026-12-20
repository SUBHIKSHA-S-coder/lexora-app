import { motion } from "framer-motion";
import { Check, CircleAlert, X } from "lucide-react";
import { STATUS } from "../utils/format";

const ICON = { APPROVED: Check, REJECTED: X, ESCALATED: CircleAlert };
const SIZES = { xs: "text-[11px] px-1.5 py-0.5 gap-1", sm: "text-[12px] px-2 py-0.5 gap-1", md: "text-[13px] px-2.5 py-1 gap-1.5", lg: "text-[15px] px-3.5 py-1.5 gap-2" };

/**
 * Decision badge for a final status. `slam` = animate in (used when a decision is made live);
 * callers that positioned the old stamp absolutely still can via className.
 */
export default function Stamp({ status, size = "md", slam = false, className = "", style }) {
  const s = STATUS[status];
  if (!s?.stamp) return null;
  const Icon = ICON[status];
  return (
    <motion.span
      initial={slam ? { opacity: 0, scale: 0.6 } : false} animate={{ opacity: 1, scale: 1 }}
      transition={{ type: "spring", stiffness: 420, damping: 24 }}
      className={`inline-flex items-center whitespace-nowrap rounded-full font-semibold ${s.pill} ${SIZES[size]} ${className}`} style={style}>
      {Icon && <Icon size={size === "lg" ? 16 : 13} strokeWidth={2.4} />}{s.stamp}
    </motion.span>
  );
}
