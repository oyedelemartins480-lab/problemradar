import type { Metadata } from "next";
import { GraphView } from "@/components/GraphView";
import { getSnapshot } from "@/lib/data";

export const metadata: Metadata = { title: "Graph" };

export default function GraphPage() {
  const snap = getSnapshot();
  const active = snap.clusters.filter((c) => c.status !== "killed");
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Evidence graph</span>
        <h1 className="page-title">How the problems connect</h1>
        <p className="page-lede">
          Bigger circles score higher. Lines join problems that are about the same thing. A local problem linked to one that
          investors or AI labs flag inherits that global signal.
        </p>
      </div>
      <GraphView clusters={active} edges={snap.edges} />
      <div className="legend" aria-hidden="true">
        <span><i style={{ background: "var(--bridge)" }} /> Global signal × local gap</span>
        <span><i style={{ background: "var(--primary)" }} /> Other problems</span>
        <span>Thicker line = more similar</span>
      </div>
    </>
  );
}
