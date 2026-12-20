import { useReducedMotion } from "framer-motion";

/*
 * Homepage hero illustration: a document travelling through the five processing steps.
 * Pure SVG (SMIL animateMotion), so it stays smooth without JavaScript animation work.
 * Illustrative only: it shows the order of steps, not live data.
 */
const PATH = "M40 70 H420 V200 H140 V330 H452";
const LEN = 380 + 130 + 280 + 130 + 312;                 // total length of PATH in user units
const NODES = [
  { x: 40, y: 70, label: "Intake", at: 0, lx: 0, ly: -26 },
  { x: 420, y: 70, label: "Understand", at: 380, lx: 0, ly: -26 },
  { x: 420, y: 200, label: "Classify", at: 510, lx: 52, ly: 5, anchor: "start" },
  { x: 140, y: 200, label: "Decide", at: 790, lx: -52, ly: 5, anchor: "end" },
  { x: 140, y: 330, label: "Route", at: 920, lx: -30, ly: 5, anchor: "end" },
];
const DUR = 7;          // seconds for one trip
const r3 = (n) => Math.round(n * 1000) / 1000;

/** keyTimes/values that flash a node when the document reaches it (fraction t of the trip). */
function flash(t) {
  const pts = [[0, 0], [t - 0.04, 0], [t, 1], [t + 0.07, 0], [1, 0]]
    .map(([k, v]) => [Math.min(1, Math.max(0, k)), v])
    .filter(([k], i, a) => i === 0 || k > a[i - 1][0]);
  if (pts[pts.length - 1][0] !== 1) pts.push([1, 0]);
  if (t === 0) return { keyTimes: "0;0.07;1", values: "1;0;0" };
  return { keyTimes: pts.map(([k]) => r3(k)).join(";"), values: pts.map(([, v]) => v).join(";") };
}

export default function AgentFlow() {
  const reduce = useReducedMotion();
  return (
    <svg viewBox="0 0 580 400" className="h-auto w-full" role="img" aria-label="A document moves through intake, understanding, classification, decision and routing, then is approved">
      <defs>
        <filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6" /></filter>
      </defs>
      {/* track */}
      <path d={PATH} fill="none" stroke="rgba(255,255,255,.14)" strokeWidth="2" />
      <path d={PATH} fill="none" stroke="#8FB0FF" strokeOpacity=".55" strokeWidth="2" className={reduce ? "" : "flow-line"} />

      {NODES.map((n) => {
        const f = flash(n.at / LEN);
        return (
          <g key={n.label}>
            <circle cx={n.x} cy={n.y} r="22" fill="#8FB0FF" opacity="0" filter="url(#glow)">
              {!reduce && <animate attributeName="opacity" dur={`${DUR}s`} repeatCount="indefinite" keyTimes={f.keyTimes} values={f.values} />}
            </circle>
            <circle cx={n.x} cy={n.y} r="13" fill="#0E2244" stroke="#8FB0FF" strokeWidth="2" />
            <circle cx={n.x} cy={n.y} r="5" fill="#8FB0FF">
              {!reduce && <animate attributeName="r" dur={`${DUR}s`} repeatCount="indefinite" keyTimes={f.keyTimes} values={f.values.split(";").map((v) => (v === "1" ? 8 : 5)).join(";")} />}
            </circle>
            <text x={n.x + n.lx} y={n.y + n.ly} textAnchor={n.anchor || "middle"} fill="#DCE5F7" fontSize="15" fontWeight="600" fontFamily="var(--font-sans)">{n.label}</text>
          </g>
        );
      })}

      {/* outcome */}
      <g>
        <rect x="456" y="312" width="112" height="36" rx="18" fill="#157A4B" />
        <path d="M476 330l5 5 9-10" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        <text x="498" y="335" fill="#fff" fontSize="14" fontWeight="700" fontFamily="var(--font-sans)">Approved</text>
        {!reduce && <animate attributeName="opacity" dur={`${DUR}s`} repeatCount="indefinite" keyTimes="0;0.9;0.97;1" values="0.45;0.45;1;1" />}
      </g>

      {/* the travelling document */}
      <g>
        {!reduce && <animateMotion dur={`${DUR}s`} repeatCount="indefinite" path={PATH} calcMode="paced" />}
        <g transform={reduce ? "translate(420 70)" : undefined}>
          <circle r="7" fill="#fff" />
          <g transform="translate(14 12)">
            <rect width="104" height="28" rx="6" fill="#fff" />
            <rect x="8" y="8" width="9" height="12" rx="1.5" fill="none" stroke="#2557D6" strokeWidth="1.6" />
            <text x="24" y="18.5" fill="#0E2244" fontSize="12.5" fontWeight="700" fontFamily="var(--font-sans)">INV-10482</text>
          </g>
        </g>
      </g>
    </svg>
  );
}
