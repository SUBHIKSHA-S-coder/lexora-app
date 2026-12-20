import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Bell, Bot, Brain, CheckSquare, FileSearch, ShieldCheck, UserCheck } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useUI } from "../context/UIContext";
import { docLabel, isFinal, STATUS } from "../utils/format";
import { EASE } from "./motion";

/*
 * Live view of the agent pipeline. Everything shown comes from the API:
 *   - which agent is working  = documents whose run is at that stage (GET /api/workflow/live)
 *   - runs / avg time / errors = agent_logs aggregates (GET /api/reports/summary → agents)
 *   - assistant activity       = chat_messages counts (summary → chatbot)
 * Nothing animates unless the backend reports work in progress.
 */
const NODES = [
  { id: "ingestion", stages: ["ingestion"], agents: ["Ingestion Agent"], name: "Ingestion", icon: ShieldCheck, does: "File checks, duplicates" },
  { id: "extraction", stages: ["extraction"], agents: ["Extraction Agent"], name: "Extraction", icon: FileSearch, does: "Text, OCR, key fields" },
  { id: "classification", stages: ["classification"], agents: ["Classification Agent"], name: "Classification", icon: Brain, does: "Type and confidence" },
  { id: "decision", stages: ["decision"], agents: ["Decision Agent"], name: "Decision", icon: CheckSquare, does: "Rules, risk, outcome" },
  { id: "escalation", stages: ["escalation"], agents: ["Escalation Agent"], name: "Escalation", icon: UserCheck, does: "Human review routing" },
  { id: "notification", stages: ["notification"], agents: ["Notification Agent"], name: "Notification", icon: Bell, does: "Tells the people involved" },
];
const OUTCOMES = [
  { status: "APPROVED", label: "approved" },
  { status: "REJECTED", label: "rejected" },
  { status: "ESCALATED", label: "sent to human review" },
];

function Connector({ active }) {
  const reduce = useReducedMotion();
  return (
    <div className="relative hidden h-px w-6 flex-none self-center xl:block" aria-hidden="true">
      <span className="absolute inset-0 bg-ink-line" />
      <svg className="absolute -top-[3px] left-0 h-[7px] w-full overflow-visible">
        <line x1="0" y1="3.5" x2="100%" y2="3.5" stroke={active ? "#8FB0FF" : "transparent"} strokeWidth="2" className={active && !reduce ? "flow-line" : ""} />
      </svg>
      <AnimatePresence>
        {active && !reduce && (
          <motion.span key="pkt" className="absolute -top-[3px] h-[7px] w-[7px] rounded-full bg-[#8FB0FF] shadow-[0_0_10px_#8FB0FF]"
            initial={{ left: "0%", opacity: 0 }} animate={{ left: ["0%", "100%"], opacity: [0, 1, 1, 0] }} exit={{ opacity: 0 }}
            transition={{ duration: 1.1, repeat: Infinity, ease: "easeInOut" }} />
        )}
      </AnimatePresence>
    </div>
  );
}

function Node({ node, docs, stats, index, onOpen }) {
  const Icon = node.icon;
  const active = docs.length > 0;
  const runs = stats.reduce((a, s) => a + (s?.runs || 0), 0);
  const fails = stats.reduce((a, s) => a + (s?.failures || 0), 0);
  const avg = stats.length ? Math.round(stats.reduce((a, s) => a + (s?.avg_ms || 0), 0) / stats.length) : 0;
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 * index, duration: 0.45, ease: EASE }}
      className={`relative w-full min-w-0 rounded-xl border p-3.5 transition-colors duration-500 xl:flex-1 ${active ? "border-[#8FB0FF]/70 bg-white/[.08]" : "border-ink-line bg-white/[.03]"}`}>
      <div className="flex items-center justify-between">
        <span className={`grid h-9 w-9 place-items-center rounded-lg transition-colors duration-500 ${active ? "bg-[#8FB0FF] text-ink" : "bg-white/[.07] text-[#B9C4DA]"}`}>
          <Icon size={18} strokeWidth={1.8} />
        </span>
        <span className={`flex items-center gap-1.5 text-[11.5px] font-medium ${active ? "text-[#CFE0FF]" : fails ? "text-[#FF9AA8]" : "text-white/40"}`}
          title={fails && !active ? `${fails} run${fails > 1 ? "s" : ""} of this agent ended with an error` : undefined}>
          <span className={`h-1.5 w-1.5 rounded-full ${active ? "pulse-dot bg-[#8FB0FF]" : fails ? "bg-[#FF9AA8]" : "bg-white/25"}`} />{active ? "Running" : "Idle"}
        </span>
      </div>
      <h3 className="mt-3 text-[14px] font-semibold leading-tight text-white">{node.name}</h3>
      <p className="mt-0.5 text-[12px] text-white/50">{node.does}</p>
      <dl className="mt-3 grid grid-cols-3 gap-1 border-t border-white/10 pt-2.5 text-[11px] text-white/50">
        <div><dt>Runs</dt><dd className="text-[13px] font-semibold tabular-nums text-white">{runs.toLocaleString("en-IN")}</dd></div>
        <div><dt>Avg</dt><dd className="text-[13px] font-semibold tabular-nums text-white">{avg}<span className="text-[10px] font-normal text-white/50"> ms</span></dd></div>
        <div><dt>Errors</dt><dd className={`text-[13px] font-semibold tabular-nums ${fails ? "text-[#FF9AA8]" : "text-white"}`}>{fails}</dd></div>
      </dl>
      <AnimatePresence>
        {docs.slice(0, 2).map((d) => (
          <motion.button key={d.id} layoutId={`doc-${d.id}`} onClick={() => onOpen(d.id)}
            initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.9 }}
            transition={{ type: "spring", stiffness: 300, damping: 28 }}
            className="mt-2 block w-full truncate rounded-md bg-white px-2 py-1 text-left text-[11.5px] font-semibold text-ink shadow">
            {docLabel(d)}
          </motion.button>
        ))}
      </AnimatePresence>
      {docs.length > 2 && <p className="mt-1 text-[11px] text-white/60">+{docs.length - 2} more</p>}
    </motion.div>
  );
}

export default function AgentNetwork({ docs, agents, chatbot }) {
  const { openDocument } = useUI();
  const byStage = useMemo(() => {
    const m = {};
    (docs || []).forEach((d) => { if (d.status === "UNDER_REVIEW" && d.current_stage) (m[d.current_stage] ||= []).push(d); });
    return m;
  }, [docs]);
  const queued = (docs || []).filter((d) => d.status === "PENDING");
  const finished = (docs || []).filter((d) => isFinal(d.status));
  const statFor = (name) => (agents || []).find((a) => a.agent === name);

  // flash the assistant node when its answered-count goes up (a real chat message was stored)
  const [chatPulse, setChatPulse] = useState(false);
  const lastChat = useRef(null);
  useEffect(() => {
    if (chatbot == null) return;
    if (lastChat.current != null && chatbot.answered > lastChat.current) {
      setChatPulse(true);
      const t = setTimeout(() => setChatPulse(false), 2500);
      lastChat.current = chatbot.answered;
      return () => clearTimeout(t);
    }
    lastChat.current = chatbot.answered;
  }, [chatbot]);

  const working = Object.values(byStage).flat().length;
  return (
    <section aria-label="Agent pipeline" className="relative overflow-hidden rounded-2xl bg-ink p-5 text-white sm:p-6">
      <div className="pointer-events-none absolute inset-0 opacity-70 [background-image:radial-gradient(rgb(143_176_255/.12)_1px,transparent_1px)] [background-size:20px_20px]" />
      <header className="relative mb-5 flex flex-wrap items-center gap-x-6 gap-y-2">
        <h2 className="text-[17px] font-semibold text-white">Agent pipeline</h2>
        <span className="flex items-center gap-2 text-[13px] text-white/60">
          <span className={`h-2 w-2 rounded-full ${working ? "pulse-dot bg-[#8FB0FF]" : "bg-white/30"}`} />
          {working ? `${working} document${working > 1 ? "s" : ""} in progress` : "Waiting for documents"}
        </span>
        <span className="text-[13px] text-white/60">Queued: <b className="tabular-nums text-white">{queued.length}</b></span>
        <span className="text-[13px] text-white/60">Completed in the last 90 s: <b className="tabular-nums text-white">{finished.length}</b></span>
      </header>
      <div className="relative grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3 xl:flex xl:flex-row xl:items-stretch xl:gap-0">
        {NODES.map((n, i) => {
          const here = n.stages.flatMap((s) => byStage[s] || []);
          const next = i < NODES.length - 1 ? NODES[i + 1].stages.flatMap((s) => byStage[s] || []) : [];
          return (
            <div key={n.id} className="contents">
              <Node node={n} index={i} docs={here} stats={n.agents.map(statFor)} onOpen={openDocument} />
              {i < NODES.length - 1 && <Connector active={next.length > 0} />}
            </div>
          );
        })}
      </div>
      <div className="relative mt-4 flex flex-wrap items-center gap-2 text-[12.5px] text-white/60" aria-live="polite">
        <span>Outcomes in the last 90 s:</span>
        {OUTCOMES.map(({ status, label }) => {
          const ds = finished.filter((d) => d.status === status);
          const human = status === "ESCALATED" && ds.length > 0;
          return (
            <motion.span key={status} layout
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${human ? "border-[#F4B860]/60 bg-[#F4B860]/15 text-[#FFD9A0]" : "border-white/10 bg-white/[.04]"}`}>
              <span className="h-1.5 w-1.5 rounded-full" style={{ background: ds.length ? STATUS[status]?.color || "#8FB0FF" : "rgb(255 255 255 / .25)" }} />
              <b className="tabular-nums text-white">{ds.length}</b> {label}
              {ds.slice(0, 2).map((d) => (
                <button key={d.id} onClick={() => openDocument(d.id)} className="ml-1 rounded bg-white/90 px-1.5 text-[11px] font-semibold text-ink hover:bg-white">{docLabel(d)}</button>
              ))}
            </motion.span>
          );
        })}
      </div>
      <div className="relative mt-4 flex flex-wrap items-center gap-4 rounded-xl border border-ink-line bg-white/[.03] px-4 py-3">
        <span className={`grid h-9 w-9 place-items-center rounded-lg transition-colors duration-500 ${chatPulse ? "bg-[#8FB0FF] text-ink" : "bg-white/[.07] text-[#B9C4DA]"}`}><Bot size={18} /></span>
        <div>
          <h3 className="text-[14px] font-semibold text-white">Assistant</h3>
          <p className="text-[12px] text-white/50" title={chatbot?.engine_detail}>
            {chatbot?.engine === "llm" ? `AI model ${chatbot.model}, with rule-based fallback` : "Rule-based mode (AI model not connected)"}
          </p>
        </div>
        <span className="ml-auto flex gap-6 text-[12px] text-white/50">
          <span>AI answers <b className="ml-1 text-[13px] tabular-nums text-white">{chatbot?.llm_answers?.toLocaleString("en-IN") ?? "–"}</b></span>
          <span>Last 24 h <b className="ml-1 text-[13px] tabular-nums text-white">{chatbot?.last_24h ?? "–"}</b></span>
          <span>All time <b className="ml-1 text-[13px] tabular-nums text-white">{chatbot?.answered?.toLocaleString("en-IN") ?? "–"}</b></span>
        </span>
      </div>
    </section>
  );
}
