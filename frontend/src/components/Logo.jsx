/** Lexora mark: a document whose spine forms an L, closed by a check. */
export function LogoMark({ size = 32, className = "", inverted = false }) {
  const bg = inverted ? "#FFFFFF" : "var(--color-ink)";
  const fg = inverted ? "var(--color-ink)" : "#FFFFFF";
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={className} aria-hidden="true">
      <rect width="32" height="32" rx="8" fill={bg} />
      <path d="M9 7h14v3.2H12.6v11.6H23V25H9z" fill={fg} />
      <path d="M16.5 15.5l2.2 2.2 4.3-4.8" fill="none" stroke="#5B8CFF" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function Logo({ size = 30, light = false, className = "" }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <LogoMark size={size} inverted={light} />
      <span className={`font-display text-[20px] font-bold tracking-[-0.02em] ${light ? "text-white" : "text-ink"}`}>Lexora</span>
    </span>
  );
}
