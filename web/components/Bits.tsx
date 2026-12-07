import { scoreTone, STAGE_LABEL } from "@/lib/format";

export function Dial({ score, size = "sm" }: { score: number; size?: "sm" | "lg" }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, score));
  return (
    <div className={`dial tone-${scoreTone(v)} ${size === "lg" ? "lg" : ""}`} role="img" aria-label={`Opportunity score ${Math.round(v)} out of 100`}>
      <svg viewBox="0 0 56 56" aria-hidden="true">
        <circle className="dial-track" cx="28" cy="28" r={r} fill="none" strokeWidth="5" />
        <circle className="dial-value" cx="28" cy="28" r={r} fill="none" strokeWidth="5" strokeDasharray={`${(v / 100) * c} ${c}`} />
      </svg>
      <span className="dial-num" aria-hidden="true">{Math.round(v)}</span>
    </div>
  );
}

export function Sparkline({ points, width = 96, height = 28 }: { points: number[]; width?: number; height?: number }) {
  if (points.length < 2) return null;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const step = width / (points.length - 1);
  const d = points.map((p, i) => `${(i * step).toFixed(1)},${(height - 3 - ((p - min) / span) * (height - 6)).toFixed(1)}`).join(" ");
  const up = points[points.length - 1] >= points[0];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <polyline points={d} fill="none" stroke={up ? "var(--success)" : "var(--danger)"} strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

export function StageTag({ stage }: { stage: string }) {
  if (stage === "spotted") return null;
  return <span className={`tag tag-stage-${stage}`}>{STAGE_LABEL[stage] ?? stage}</span>;
}

export function Delta({ value }: { value: number | null }) {
  if (value === null || value === 0) return null;
  return (
    <span className={`delta ${value > 0 ? "up" : "down"}`} aria-label={`${value > 0 ? "up" : "down"} ${Math.abs(value)} points this week`}>
      {value > 0 ? "▲" : "▼"} {Math.abs(value)}
    </span>
  );
}
