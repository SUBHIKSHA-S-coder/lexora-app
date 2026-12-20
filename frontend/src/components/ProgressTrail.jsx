import { motion, useReducedMotion } from "framer-motion";
import { STATUS } from "../utils/format";

const ORDER = ["ingestion", "extraction", "classification", "decision", "escalation", "notification"];
const SHORT = { ingestion: "Intake", extraction: "Understanding", classification: "Classification", decision: "Decision",
  escalation: "Routing", notification: "Notification" };

/** One segment per agent, filling in as the document's run reports each stage. */
export default function ProgressTrail({ doc }) {
  const reduce = useReducedMotion();
  const done = doc.status === "PENDING" ? 0
    : doc.current_stage === "done" || STATUS[doc.status]?.stamp ? ORDER.length
      : Math.max(0, ORDER.indexOf(doc.current_stage));
  const color = STATUS[doc.status]?.stamp ? STATUS[doc.status].color : "var(--color-accent)";
  const current = done < ORDER.length ? SHORT[ORDER[done]] : null;
  return (
    <div>
      <ol className="grid grid-cols-6 gap-1" aria-label={done >= ORDER.length ? "All steps complete" : `Step ${done + 1} of 6: ${current}`}>
        {ORDER.map((k, i) => {
          const state = i < done ? "done" : i === done && done < ORDER.length ? "now" : "todo";
          return (
            <li key={k} title={SHORT[k]} className="relative h-1.5 overflow-hidden rounded-full bg-[#E8ECF2]">
              <motion.span className="absolute inset-y-0 left-0 rounded-full" style={{ background: color }}
                initial={false} animate={{ width: state === "done" ? "100%" : state === "now" ? (reduce ? "50%" : ["15%", "70%", "15%"]) : "0%" }}
                transition={state === "now" && !reduce ? { duration: 1.4, repeat: Infinity, ease: "easeInOut" } : { duration: 0.5, ease: [0.22, 1, 0.36, 1] }} />
            </li>
          );
        })}
      </ol>
      {current && doc.status !== "PENDING" && <p className="mt-1.5 text-[12px] text-accent">{current} in progress</p>}
      {doc.status === "PENDING" && <p className="mt-1.5 text-[12px] text-muted">Queued</p>}
    </div>
  );
}
