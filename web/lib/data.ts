import fs from "node:fs";
import path from "node:path";

export type Breakdown = Record<
  "severity" | "frequency" | "trend" | "global_signal" | "local_gap" | "buildability",
  { value: number; weight: number; points: number; explain: string }
>;

export type Evidence = {
  problem: string;
  who: string | null;
  quote: string | null;
  severity: number | null;
  region: string;
  why_now: string | null;
  existing: string[];
  title: string;
  url: string;
  source: { id: string; name: string; tier: string | null };
  date: string | null;
};

export type Brief = {
  title: string;
  problem: string;
  who_suffers: string;
  why_now: string;
  global_signal: string;
  local_gap: string;
  mvp: string;
  validation_questions: string[];
  risks: string[];
};

export type Cluster = {
  id: string;
  title: string;
  statement: string;
  sector: string;
  score: number;
  breakdown: Breakdown;
  size: number;
  source_count: number;
  is_bridge: boolean;
  first_seen: string | null;
  last_seen: string | null;
  regions: string[];
  tiers: string[];
  brief: Brief | null;
  evidence: Evidence[];
  history: { day: string; score: number; size: number }[];
  status: "spotted" | "validated" | "building" | "shipped" | "killed";
  status_note: string | null;
};

export type SourceRow = {
  id: string;
  name: string;
  type: string;
  tier: string;
  region: string;
  url: string;
  weight: number;
  verify: boolean;
  state: "healthy" | "degraded" | "failing" | "never_run" | "disabled";
  consecutive_failures: number;
  last_ok: string | null;
  last_attempt: string | null;
  last_error: string | null;
  last_item_count: number;
  items_total: number;
};

export type EvalRun = {
  run_at: string;
  prompt_version: string;
  model: string;
  labels: { total: number; synthetic: number };
  n: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number;
  recall: number;
  f1: number;
  accuracy: number;
  sector_accuracy: number | null;
  severity_mae: number | null;
  cost_usd: number;
  errors: { id: string; title: string; expected: boolean; got: boolean; statement: string | null }[];
};

export type Snapshot = {
  generated_at: string;
  site: { title: string; tagline: string };
  demo: boolean;
  stats: {
    items: number;
    extractions: number;
    problems: number;
    clusters: number;
    bridges: number;
    sources_total: number;
    sources_healthy: number;
    spend_30d_usd: number;
  };
  spend: { day: string; usd: number; tokens: number }[];
  clusters: Cluster[];
  edges: { a: string; b: string; similarity: number }[];
  sources: SourceRow[];
  evals: EvalRun[];
};

const EMPTY: Snapshot = {
  generated_at: new Date().toISOString(),
  site: { title: "ProblemRadar", tagline: "Global signal. Local gaps." },
  demo: false,
  stats: { items: 0, extractions: 0, problems: 0, clusters: 0, bridges: 0, sources_total: 0, sources_healthy: 0, spend_30d_usd: 0 },
  spend: [],
  clusters: [],
  edges: [],
  sources: [],
  evals: [],
};

let cached: Snapshot | null = null;

/** Read at build time. The pipeline writes public/data/snapshot.json. */
export function getSnapshot(): Snapshot {
  if (cached) return cached;
  const file = path.join(process.cwd(), "public", "data", "snapshot.json");
  cached = fs.existsSync(file) ? (JSON.parse(fs.readFileSync(file, "utf8")) as Snapshot) : EMPTY;
  return cached;
}
