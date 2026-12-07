"use client";

import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import type { SimulationLinkDatum, SimulationNodeDatum } from "d3-force";
import { useRouter } from "next/navigation";
import { useMemo } from "react";
import type { Cluster } from "@/lib/data";

type N = SimulationNodeDatum & { id: string; c: Cluster; r: number };
type L = SimulationLinkDatum<N> & { similarity: number };

const W = 960;
const H = 620;

function wrap(text: string, max = 18): string[] {
  const words = text.split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if ((cur + " " + w).trim().length > max && cur) { lines.push(cur); cur = w; } else cur = (cur + " " + w).trim();
    if (lines.length === 2) break;
  }
  if (lines.length < 2 && cur) lines.push(cur);
  if (lines.join(" ").length < text.length) lines[lines.length - 1] = lines[lines.length - 1].replace(/\W*$/, "…");
  return lines.slice(0, 2);
}

export function GraphView({ clusters, edges }: { clusters: Cluster[]; edges: { a: string; b: string; similarity: number }[] }) {
  const router = useRouter();

  // Layout is computed once, synchronously: no jitter, no layout shift, cheap on low-end phones.
  const { nodes, links, box } = useMemo(() => {
    const nodes: N[] = clusters.map((c) => ({ id: c.id, c, r: 18 + (c.score / 100) * 30 }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const links: L[] = edges
      .filter((e) => byId.has(e.a) && byId.has(e.b))
      .map((e) => ({ source: byId.get(e.a)!, target: byId.get(e.b)!, similarity: e.similarity }));
    const sim = forceSimulation(nodes)
      .force("charge", forceManyBody().strength(-420))
      .force("link", forceLink<N, L>(links).distance((l) => 190 - l.similarity * 80).strength(0.6))
      .force("collide", forceCollide<N>().radius((n) => n.r + 46))
      .force("x", forceX(W / 2).strength(0.05))
      .force("y", forceY(H / 2).strength(0.08))
      .force("center", forceCenter(W / 2, H / 2))
      .stop();
    for (let i = 0; i < 400; i++) sim.tick();
    nodes.forEach((n) => {
      n.x = Math.max(n.r + 60, Math.min(W - n.r - 60, n.x ?? W / 2));
      n.y = Math.max(n.r + 10, Math.min(H - n.r - 40, n.y ?? H / 2));
    });
    // Fit the viewBox to the laid-out nodes (labels sit below each circle).
    const pad = 70;
    const xs = nodes.flatMap((n) => [(n.x ?? 0) - n.r - pad, (n.x ?? 0) + n.r + pad]);
    const ys = nodes.flatMap((n) => [(n.y ?? 0) - n.r - 24, (n.y ?? 0) + n.r + 52]);
    const box = nodes.length
      ? { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) }
      : { x: 0, y: 0, w: W, h: H };
    return { nodes, links, box };
  }, [clusters, edges]);

  if (!clusters.length) {
    return <div className="empty"><h2>No problems to map yet</h2><p>Run the pipeline and the graph fills in.</p></div>;
  }

  const go = (id: string) => router.push(`/problem/${id}/`);

  return (
    <div className="graph-wrap">
      <svg viewBox={`${box.x} ${box.y} ${box.w} ${box.h}`} style={{ maxHeight: "75vh" }} role="group" aria-label="Problem graph. Each circle is a problem; lines join related problems.">
        {links.map((l, i) => {
          const s = l.source as N;
          const t = l.target as N;
          return <line key={i} className="g-edge" x1={s.x} y1={s.y} x2={t.x} y2={t.y} strokeWidth={1 + (l.similarity - 0.4) * 5} strokeOpacity={0.4 + l.similarity * 0.4} />;
        })}
        {nodes.map((n) => {
          const lines = wrap(n.c.title);
          const cls = `g-node ${n.c.is_bridge ? "bridge" : ""} ${n.c.status === "killed" ? "killed" : ""}`;
          return (
            <g
              key={n.id}
              className={cls}
              transform={`translate(${n.x},${n.y})`}
              tabIndex={0}
              role="link"
              aria-label={`${n.c.title}, score ${Math.round(n.c.score)}${n.c.is_bridge ? ", global signal and local gap" : ""}`}
              onClick={() => go(n.id)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(n.id); } }}
            >
              <circle r={n.r} />
              <text className="g-score" textAnchor="middle" dy="0.35em">{Math.round(n.c.score)}</text>
              {lines.map((ln, i) => (
                <text key={i} textAnchor="middle" y={n.r + 16 + i * 15}>{ln}</text>
              ))}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
