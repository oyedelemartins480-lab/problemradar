export const SECTOR_LABEL: Record<string, string> = {
  fintech: "Fintech",
  agritech: "Agritech",
  health: "Health",
  edtech: "Edtech",
  devtools: "Dev tools",
  ai: "AI",
  logistics: "Logistics",
  gov: "Gov & regulation",
  commerce: "Commerce",
  energy: "Energy",
  media: "Media",
  other: "Other",
};

export const TIER_LABEL: Record<string, string> = {
  global_vc: "Global VC",
  ai_lab: "AI lab",
  bigtech_eng: "Big tech eng",
  builder_community: "Builder community",
  africa_news: "African tech news",
  africa_company: "African company",
  regulator: "Regulator",
  complaints: "Complaints",
  app_reviews: "App reviews",
  jobs: "Jobs",
};

export const REGION_LABEL: Record<string, string> = { global: "Global", africa: "Africa", nigeria: "Nigeria" };

export const STAGE_LABEL: Record<string, string> = {
  spotted: "Spotted",
  validated: "Validated",
  building: "Building",
  shipped: "Shipped",
  killed: "Killed",
};

export const COMPONENT_LABEL: Record<string, string> = {
  severity: "Severity",
  frequency: "Frequency",
  trend: "Trend",
  global_signal: "Global signal",
  local_gap: "Local gap",
  buildability: "Buildability",
};

export function timeAgo(iso: string | null, now = Date.now()): string {
  if (!iso) return "unknown";
  const diff = Math.max(0, now - new Date(iso).getTime());
  const h = Math.floor(diff / 3.6e6);
  if (h < 1) return "just now";
  if (h < 24) return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 30) return `${d}d ago`;
  return `${Math.floor(d / 30)}mo ago`;
}

export function shortDate(iso: string | null): string {
  if (!iso) return "-";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "Africa/Lagos" });
}

export function scoreTone(score: number): "high" | "mid" | "low" {
  return score >= 75 ? "high" : score >= 55 ? "mid" : "low";
}

export function delta(history: { score: number }[]): number | null {
  if (history.length < 2) return null;
  return Math.round(history[history.length - 1].score - history[Math.max(0, history.length - 8)].score);
}

export const pct = (v: number) => `${Math.round(v * 100)}%`;
export const base = process.env.NEXT_PUBLIC_BASE_PATH || "";
