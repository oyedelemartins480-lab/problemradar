"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import type { Cluster } from "@/lib/data";
import { delta, REGION_LABEL, SECTOR_LABEL, timeAgo } from "@/lib/format";
import { Delta, Dial, Sparkline, StageTag } from "./Bits";
import { IconSearch } from "./icons";

type View = "all" | "bridge" | "pipeline";
type Sort = "score" | "trend" | "recent";

export function Board({ clusters, generatedAt }: { clusters: Cluster[]; generatedAt: string }) {
  const [view, setView] = useState<View>("all");
  const [sector, setSector] = useState("all");
  const [region, setRegion] = useState("all");
  const [sort, setSort] = useState<Sort>("score");
  const [q, setQ] = useState("");
  const now = new Date(generatedAt).getTime();

  const sectors = useMemo(() => {
    const counts = new Map<string, number>();
    clusters.forEach((c) => counts.set(c.sector, (counts.get(c.sector) ?? 0) + 1));
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [clusters]);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = clusters.filter((c) => {
      if (view === "bridge" && !c.is_bridge) return false;
      if (view === "pipeline" && c.status === "spotted") return false;
      if (view !== "pipeline" && c.status === "killed") return false;
      if (sector !== "all" && c.sector !== sector) return false;
      if (region !== "all" && !c.regions.includes(region)) return false;
      if (needle && !`${c.title} ${c.statement} ${c.brief?.problem ?? ""}`.toLowerCase().includes(needle)) return false;
      return true;
    });
    const by: Record<Sort, (a: Cluster, b: Cluster) => number> = {
      score: (a, b) => b.score - a.score,
      trend: (a, b) => (delta(b.history) ?? 0) - (delta(a.history) ?? 0),
      recent: (a, b) => (b.last_seen ?? "").localeCompare(a.last_seen ?? ""),
    };
    return list.sort(by[sort]);
  }, [clusters, view, sector, region, sort, q]);

  const bridges = clusters.filter((c) => c.is_bridge && c.status !== "killed").length;
  const inPipeline = clusters.filter((c) => c.status !== "spotted").length;
  const reset = () => { setView("all"); setSector("all"); setRegion("all"); setQ(""); };

  return (
    <>
      <div className="filters">
        <div className="search-wrap">
          <IconSearch />
          <label htmlFor="q" className="sr-only">Search problems</label>
          <input id="q" className="search" type="search" placeholder="Search problems, e.g. transfers, clinics, KYC" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="filter-row" role="group" aria-label="View">
          <button className="chip" aria-pressed={view === "all"} onClick={() => setView("all")}>All problems</button>
          <button className="chip" aria-pressed={view === "bridge"} onClick={() => setView("bridge")}>
            Global signal × local gap <span className="count">{bridges}</span>
          </button>
          <button className="chip" aria-pressed={view === "pipeline"} onClick={() => setView("pipeline")}>
            My pipeline <span className="count">{inPipeline}</span>
          </button>
          <label className="sr-only" htmlFor="sector">Sector</label>
          <select id="sector" className="select" value={sector} onChange={(e) => setSector(e.target.value)}>
            <option value="all">All sectors</option>
            {sectors.map(([s, n]) => <option key={s} value={s}>{SECTOR_LABEL[s] ?? s} ({n})</option>)}
          </select>
          <label className="sr-only" htmlFor="region">Region</label>
          <select id="region" className="select" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="all">All regions</option>
            <option value="nigeria">Nigeria</option>
            <option value="africa">Africa</option>
            <option value="global">Global</option>
          </select>
          <label className="sr-only" htmlFor="sort">Sort by</label>
          <select id="sort" className="select" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="score">Highest score</option>
            <option value="trend">Rising fastest</option>
            <option value="recent">Most recent</option>
          </select>
        </div>
      </div>

      <p className="sr-only" aria-live="polite">{shown.length} problems shown</p>

      {shown.length === 0 ? (
        <div className="empty">
          <h2>No problems match these filters</h2>
          <p>Try a different sector or region, or clear the search.</p>
          <button className="btn btn-secondary" onClick={reset}>Clear filters</button>
        </div>
      ) : (
        <ol className="list" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {shown.map((c, i) => (
            <li key={c.id}>
              <Link href={`/problem/${c.id}/`} className={`card ${c.status === "killed" ? "is-killed" : ""}`} style={{ animationDelay: `${Math.min(i, 8) * 30}ms` }}>
                <Dial score={c.score} />
                <div className="card-body">
                  <h2 className="card-title">{c.title}</h2>
                  <p className="card-statement">{c.brief?.problem ?? c.statement}</p>
                  <div className="card-foot">
                    <div className="tags">
                      {c.is_bridge && <span className="tag tag-bridge">Global signal × local gap</span>}
                      <StageTag stage={c.status} />
                      <span className="tag">{SECTOR_LABEL[c.sector] ?? c.sector}</span>
                      {c.regions.filter((r) => r !== "global").map((r) => <span key={r} className="tag">{REGION_LABEL[r]}</span>)}
                    </div>
                    <span className="card-meta">
                      {c.source_count} sources · {c.size} mentions · {timeAgo(c.last_seen, now)}
                    </span>
                  </div>
                </div>
                <div className="card-side">
                  <Sparkline points={c.history.map((h) => h.score)} />
                  <Delta value={delta(c.history)} />
                </div>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
